"""Analytics queries (section 7.7). Phase 0 computes live; Phase 4 moves heavy ones to materialised views."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Float, and_, case, cast, distinct, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import (
    Bidder,
    BidResult,
    BidTracking,
    ExtractedFields,
    KeywordProfile,
    Organisation,
    ResultsQueueItem,
    SourcePortal,
    Tender,
)
from app.services.filters import list_statement, profile_to_filters, row_to_item, tender_conditions
from app.services.relevance import matched_keywords

ACTIVE_STAGES = ("identified", "reviewing", "go", "preparing", "submitted", "tech_eval", "fin_eval")


def _now() -> datetime:
    return datetime.now(IST)


def _today_start() -> datetime:
    return datetime.combine(_now().date(), time.min, tzinfo=IST)


def _f(v: Any) -> float:
    return float(v) if v is not None else 0.0


def us_bidder_ids(db: Session, org_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(Bidder.id).where(Bidder.org_id == org_id, Bidder.is_us.is_(True))))


def result_date_expr() -> Any:
    return func.coalesce(BidResult.award_date, Tender.bid_open_at, Tender.bid_end_at)


# ---------------------------------------------------------------- dashboard


def overview(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
    now = _now()
    today = _today_start()
    base = [Tender.org_id == org_id]

    new_relevant_today = db.scalar(
        select(func.count(Tender.id)).where(*base, Tender.published_at >= today, Tender.relevance_score >= 50)
    ) or 0

    closing_conds = [
        *base,
        BidTracking.stage.in_(ACTIVE_STAGES),
        Tender.bid_end_at >= now,
        Tender.bid_end_at < now + timedelta(days=7),
    ]
    closing_7d = db.scalar(
        select(func.count(Tender.id)).join(BidTracking, BidTracking.tender_id == Tender.id).where(*closing_conds)
    ) or 0

    profiles = list(
        db.scalars(select(KeywordProfile).where(KeywordProfile.user_id == user_id, KeywordProfile.active.is_(True)))
    )
    if not profiles:
        profiles = list(db.scalars(select(KeywordProfile).where(KeywordProfile.org_id == org_id, KeywordProfile.active.is_(True))))
    open_value = 0.0
    if profiles:
        any_profile = or_(*[and_(*tender_conditions(profile_to_filters(p), org_id)) for p in profiles])
        open_value = _f(
            db.scalar(select(func.sum(Tender.tender_value)).where(any_profile, Tender.status == "open", Tender.bid_end_at >= now))
        )

    us = us_bidder_ids(db, org_id)
    year_ago = now - timedelta(days=365)
    win_rate = None
    if us:
        row = db.execute(
            select(func.count(BidResult.id), func.count(BidResult.id).filter(BidResult.is_winner))
            .join(Tender, Tender.id == BidResult.tender_id)
            .where(BidResult.bidder_id.in_(us), result_date_expr() >= year_ago)
        ).one()
        win_rate = (row[1] / row[0]) if row[0] else None

    queue_pending = db.scalar(
        select(func.count(ResultsQueueItem.id)).where(ResultsQueueItem.org_id == org_id, ResultsQueueItem.status == "pending")
    ) or 0

    closing_rows = db.execute(list_statement(closing_conds, "deadline").limit(8))
    closing_soon = [row_to_item(r) for r in closing_rows]

    kw = sorted({k for p in profiles for k in (p.include_keywords or [])})
    new_rows = db.execute(
        list_statement(
            [*base, Tender.status == "open", Tender.published_at >= now - timedelta(days=3), Tender.relevance_score >= 40],
            "relevance",
        ).limit(8)
    ).all()
    new_for_you = []
    for r in new_rows:
        item = row_to_item(r)
        new_for_you.append({**item.model_dump(mode="json"), "matched": matched_keywords(kw, r[0].title, r[0].description)})

    return {
        "kpis": {
            "new_relevant_today": new_relevant_today,
            "closing_7d_tracked": closing_7d,
            "open_value_matching": open_value,
            "win_rate_12m": win_rate,
            "results_pending": queue_pending,
        },
        "closing_soon": [c.model_dump(mode="json") for c in closing_soon],
        "new_for_you": new_for_you,
        "weekly_by_portal": weekly_by_family(db, org_id, weeks=12),
        "value_by_state": value_by_state(db, org_id),
        "win_loss_trend": win_loss_trend(db, org_id, months=12),
        "source_health": source_health(db, org_id),
    }


def weekly_by_family(db: Session, org_id: uuid.UUID, weeks: int = 12) -> list[dict[str, Any]]:
    start = _today_start() - timedelta(weeks=weeks)
    wk = func.date_trunc("week", func.timezone("Asia/Kolkata", Tender.published_at))
    rows = db.execute(
        select(wk.label("wk"), SourcePortal.family, func.count(Tender.id))
        .join(SourcePortal, SourcePortal.id == Tender.portal_id)
        .where(Tender.org_id == org_id, Tender.published_at >= start)
        .group_by(wk, SourcePortal.family)
        .order_by(wk)
    ).all()
    buckets: dict[str, dict[str, Any]] = {}
    for w, fam, n in rows:
        key = w.date().isoformat()
        buckets.setdefault(key, {"period": key})[fam] = n
    return list(buckets.values())


def value_by_state(db: Session, org_id: uuid.UUID, limit: int = 12) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Tender.state, func.sum(Tender.tender_value), func.count(Tender.id))
        .where(Tender.org_id == org_id, Tender.status == "open", Tender.state.is_not(None))
        .group_by(Tender.state)
        .order_by(func.sum(Tender.tender_value).desc().nulls_last())
        .limit(limit)
    ).all()
    return [{"state": s, "value": _f(v), "count": n} for s, v, n in rows]


def win_loss_trend(db: Session, org_id: uuid.UUID, months: int = 12) -> list[dict[str, Any]]:
    us = us_bidder_ids(db, org_id)
    if not us:
        return []
    start = (_now().replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    m = func.to_char(func.timezone("Asia/Kolkata", result_date_expr()), "YYYY-MM")
    rows = db.execute(
        select(m.label("m"), func.count().filter(BidResult.is_winner), func.count().filter(~BidResult.is_winner))
        .join(Tender, Tender.id == BidResult.tender_id)
        .where(BidResult.bidder_id.in_(us), result_date_expr() >= start)
        .group_by(m)
        .order_by(m)
    ).all()
    return [{"period": p, "won": w, "lost": lo} for p, w, lo in rows]


def source_health(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    order = {"ok": 0, "warning": 1, "down": 2}
    out: dict[str, dict[str, Any]] = {}
    for p in db.scalars(select(SourcePortal).where(SourcePortal.org_id == org_id).order_by(SourcePortal.family)):
        cur = out.setdefault(p.family, {"family": p.family, "health": "ok", "portals": 0, "last_run_at": None})
        cur["portals"] += 1
        if p.enabled and order.get(p.health, 0) > order.get(cur["health"], 0):
            cur["health"] = p.health
        if p.last_run_at and (cur["last_run_at"] is None or p.last_run_at > cur["last_run_at"]):
            cur["last_run_at"] = p.last_run_at
    return list(out.values())


# ---------------------------------------------------------------- analytics tabs


def _range_conds(org_id: uuid.UUID, frm: date | None, to: date | None, state: list[str], portal: list[str], category: list[str]) -> list[Any]:
    c: list[Any] = [Tender.org_id == org_id]
    if frm:
        c.append(Tender.published_at >= datetime.combine(frm, time.min, tzinfo=IST))
    if to:
        c.append(Tender.published_at < datetime.combine(to + timedelta(days=1), time.min, tzinfo=IST))
    if state:
        c.append(Tender.state.in_(state))
    if portal:
        c.append(Tender.portal_id.in_(select(SourcePortal.id).where(SourcePortal.code.in_(portal))))
    if category:
        c.append(Tender.category.in_(category))
    return c


def market(db: Session, org_id: uuid.UUID, **kw: Any) -> dict[str, Any]:
    c = _range_conds(org_id, **kw)
    m = func.to_char(func.timezone("Asia/Kolkata", Tender.published_at), "YYYY-MM")
    rows = db.execute(
        select(m, SourcePortal.family, func.count(Tender.id), func.sum(Tender.tender_value))
        .join(SourcePortal, SourcePortal.id == Tender.portal_id)
        .where(*c, Tender.published_at.is_not(None))
        .group_by(m, SourcePortal.family)
        .order_by(m)
    ).all()
    volume: dict[str, dict[str, Any]] = {}
    value: dict[str, dict[str, Any]] = {}
    for period, fam, n, v in rows:
        volume.setdefault(period, {"period": period})[fam] = n
        value.setdefault(period, {"period": period})[fam] = _f(v)
    by_state = db.execute(
        select(Tender.state, func.count(Tender.id), func.sum(Tender.tender_value))
        .where(*c, Tender.state.is_not(None))
        .group_by(Tender.state)
        .order_by(func.count(Tender.id).desc())
        .limit(15)
    ).all()
    by_cat = db.execute(
        select(Tender.category, func.count(Tender.id), func.sum(Tender.tender_value)).where(*c).group_by(Tender.category)
    ).all()
    tags = db.execute(
        select(func.unnest(Tender.product_tags).label("tag"), func.count())
        .where(*c)
        .group_by(literal_column("tag"))
        .order_by(func.count().desc())
        .limit(12)
    ).all()
    families = sorted({r[1] for r in rows})
    return {
        "families": families,
        "volume": list(volume.values()),
        "value": list(value.values()),
        "by_state": [{"state": s, "count": n, "value": _f(v)} for s, n, v in by_state],
        "by_category": [{"category": cat, "count": n, "value": _f(v)} for cat, n, v in by_cat],
        "by_tag": [{"tag": t, "count": n} for t, n in tags],
    }


def price_items(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    item = func.jsonb_array_elements(ExtractedFields.boq_items).table_valued("value").render_derived()
    name = item.c.value.op("->>")("item")
    rows = db.execute(
        select(name.label("name"), func.count(distinct(ExtractedFields.tender_id)))
        .select_from(ExtractedFields)
        .join(item, literal_column("true"))
        .join(BidResult, BidResult.tender_id == ExtractedFields.tender_id)
        .where(ExtractedFields.org_id == org_id)
        .group_by(name)
        .order_by(func.count(distinct(ExtractedFields.tender_id)).desc())
    ).all()
    return [{"item": n, "tenders": c} for n, c in rows if n]


def _unit_price_rows(db: Session, org_id: uuid.UUID, item: str, bidder_id: uuid.UUID | None = None) -> list[tuple[Any, ...]]:
    """(tender_id, date, rank, unit_price, bidder_name) for results whose main BOQ item matches."""
    elem = func.jsonb_array_elements(ExtractedFields.boq_items).table_valued("value").render_derived()
    qty = cast(elem.c.value.op("->>")("qty"), Float)
    conds = [
        ExtractedFields.org_id == org_id,
        elem.c.value.op("->>")("item") == item,
        BidResult.quoted_price.is_not(None),
        qty > 0,
    ]
    if bidder_id:
        conds.append(BidResult.bidder_id == bidder_id)
    stmt = (
        select(Tender.id, result_date_expr(), BidResult.rank, (cast(BidResult.quoted_price, Float) / qty), Bidder.name)
        .select_from(ExtractedFields)
        .join(elem, literal_column("true"))
        .join(Tender, Tender.id == ExtractedFields.tender_id)
        .join(BidResult, BidResult.tender_id == Tender.id)
        .join(Bidder, Bidder.id == BidResult.bidder_id)
        .where(*conds)
        .order_by(result_date_expr())
    )
    return [tuple(r) for r in db.execute(stmt).all()]


def prices(db: Session, org_id: uuid.UUID, item: str | None) -> dict[str, Any]:
    items = price_items(db, org_id)
    if not item and items:
        item = items[0]["item"]
    series: list[dict[str, Any]] = []
    l1_points: list[dict[str, Any]] = []
    if item:
        by_month: dict[str, list[float]] = defaultdict(list)
        for tid, d, rank, up, bname in _unit_price_rows(db, org_id, item):
            if d is None:
                continue
            key = d.astimezone(IST).strftime("%Y-%m")
            by_month[key].append(float(up))
            if rank == 1:
                l1_points.append({"date": d.isoformat(), "unit_price": round(float(up), 2), "bidder": bname, "tender_id": str(tid)})
        for k in sorted(by_month):
            vals = sorted(by_month[k])
            n = len(vals)
            med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
            series.append({"period": k, "min": round(vals[0], 2), "median": round(med, 2), "max": round(vals[-1], 2), "bids": n})

    # L1–L2 gap distribution across all tenders with at least 2 priced ranks.
    l1 = select(BidResult.tender_id, BidResult.quoted_price.label("p")).where(BidResult.rank == 1, BidResult.org_id == org_id).subquery()
    l2 = select(BidResult.tender_id, BidResult.quoted_price.label("p")).where(BidResult.rank == 2, BidResult.org_id == org_id).subquery()
    gaps = [
        float(g)
        for (g,) in db.execute(
            select(((l2.c.p - l1.c.p) / l1.c.p * 100)).select_from(l1).join(l2, l2.c.tender_id == l1.c.tender_id).where(l1.c.p > 0)
        ).all()
        if g is not None
    ]
    edges = [0, 1, 2, 3, 5, 7.5, 10, 15, 20, 1e9]
    labels = ["0–1%", "1–2%", "2–3%", "3–5%", "5–7.5%", "7.5–10%", "10–15%", "15–20%", "20%+"]
    dist = [{"bucket": labels[i], "count": sum(1 for g in gaps if edges[i] <= g < edges[i + 1])} for i in range(len(labels))]
    avg_gap = round(sum(gaps) / len(gaps), 2) if gaps else None
    return {"items": items, "item": item, "series": series, "l1_points": l1_points, "gap_distribution": dist, "avg_l1_l2_gap_pct": avg_gap}


def buyers(db: Session, org_id: uuid.UUID, **kw: Any) -> dict[str, Any]:
    c = _range_conds(org_id, **kw)
    us = us_bidder_ids(db, org_id)
    rows = db.execute(
        select(Organisation.id, Organisation.name, Organisation.state, func.count(Tender.id), func.sum(Tender.tender_value))
        .join(Tender, Tender.buyer_id == Organisation.id)
        .where(*c)
        .group_by(Organisation.id)
        .order_by(func.sum(Tender.tender_value).desc().nulls_last())
        .limit(20)
    ).all()
    ids = [r[0] for r in rows]
    perf: dict[uuid.UUID, tuple[int, int]] = {}
    if us and ids:
        for bid, part, wins in db.execute(
            select(Tender.buyer_id, func.count(BidResult.id), func.count(BidResult.id).filter(BidResult.is_winner))
            .join(BidResult, BidResult.tender_id == Tender.id)
            .where(Tender.buyer_id.in_(ids), BidResult.bidder_id.in_(us))
            .group_by(Tender.buyer_id)
        ).all():
            perf[bid] = (part, wins)
    out = []
    for bid, name, state, n, v in rows:
        part, wins = perf.get(bid, (0, 0))
        out.append({
            "buyer_id": str(bid), "buyer": name, "state": state, "tenders": n, "value": _f(v),
            "our_bids": part, "our_wins": wins, "our_win_rate": (wins / part) if part else None,
        })
    return {"top_buyers": out}


def performance(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    counts = dict(
        db.execute(select(BidTracking.stage, func.count(BidTracking.id)).where(BidTracking.org_id == org_id).group_by(BidTracking.stage)).all()
    )
    total = sum(counts.values())
    bid_stages = ("submitted", "tech_eval", "fin_eval", "won", "lost")
    decided = total - counts.get("identified", 0) - counts.get("reviewing", 0)
    funnel = [
        {"stage": "Identified", "count": total},
        {"stage": "Reviewed", "count": decided},
        {"stage": "Go", "count": total - counts.get("identified", 0) - counts.get("reviewing", 0) - counts.get("no_go", 0)},
        {"stage": "Bid submitted", "count": sum(counts.get(s, 0) for s in bid_stages)},
        {"stage": "Won", "count": counts.get("won", 0)},
    ]
    reasons = db.execute(
        select(BidTracking.stage, BidTracking.decision_reason, func.count())
        .where(BidTracking.org_id == org_id, BidTracking.stage.in_(("no_go", "lost")), BidTracking.decision_reason.is_not(None))
        .group_by(BidTracking.stage, BidTracking.decision_reason)
        .order_by(func.count().desc())
    ).all()
    us = us_bidder_ids(db, org_id)
    rank_dist: list[dict[str, Any]] = []
    if us:
        rank_dist = [
            {"rank": f"L{r}" if r else "?", "count": n}
            for r, n in db.execute(
                select(BidResult.rank, func.count()).where(BidResult.bidder_id.in_(us)).group_by(BidResult.rank).order_by(BidResult.rank)
            ).all()
        ]
    return {
        "stages": [{"stage": s, "count": n} for s, n in counts.items()],
        "funnel": funnel,
        "no_go_reasons": [{"reason": r, "count": n} for s, r, n in reasons if s == "no_go"],
        "loss_reasons": [{"reason": r, "count": n} for s, r, n in reasons if s == "lost"],
        "our_rank_distribution": rank_dist,
        "win_loss_trend": win_loss_trend(db, org_id, months=12),
    }


# ---------------------------------------------------------------- competitors


def competitor_stats_stmt(org_id: uuid.UUID) -> Any:
    disc = case(
        (and_(Tender.tender_value > 0, BidResult.quoted_price.is_not(None)),
         (Tender.tender_value - BidResult.quoted_price) / Tender.tender_value * 100),
        else_=None,
    )
    return (
        select(
            Bidder,
            func.count(distinct(BidResult.tender_id)).label("participated"),
            func.count(BidResult.id).filter(BidResult.is_winner).label("wins"),
            func.avg(disc).label("avg_discount"),
            func.count(distinct(Tender.state)).label("states_active"),
            func.max(result_date_expr()).label("last_seen"),
            func.coalesce(func.sum(case((BidResult.is_winner, func.coalesce(BidResult.awarded_value, BidResult.quoted_price)), else_=0)), 0).label("won_value"),
        )
        .select_from(Bidder)
        .outerjoin(BidResult, BidResult.bidder_id == Bidder.id)
        .outerjoin(Tender, Tender.id == BidResult.tender_id)
        .where(Bidder.org_id == org_id)
        .group_by(Bidder.id)
    )


def competitors_summary(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    stmt = competitor_stats_stmt(org_id).where(Bidder.is_us.is_(False)).order_by(literal_column("wins").desc()).limit(12)
    top = []
    for r in db.execute(stmt):
        b = r[0]
        top.append({
            "id": str(b.id), "name": b.name, "participated": r.participated, "wins": r.wins,
            "win_rate": (r.wins / r.participated) if r.participated else 0,
            "avg_discount_pct": round(float(r.avg_discount), 2) if r.avg_discount is not None else None,
            "won_value": _f(r.won_value),
        })
    return {"top": top}
