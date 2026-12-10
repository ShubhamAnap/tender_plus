from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, literal_column, select, update
from sqlalchemy.orm import aliased

from app.core.config import IST
from app.core.deps import DB, CurrentUser, Manager, audit
from app.core.errors import ApiError, not_found
from app.models import Bidder, BidResult, ExtractedFields, Tender
from app.schemas.common import Page
from app.schemas.misc import (
    CompareBidder,
    CompareEntry,
    CompareOut,
    CompareTender,
    CompetitorListItem,
    CompetitorProfile,
    CompetitorRecentResult,
    CompetitorUpdate,
    HeadToHead,
    MergeIn,
    MergeSuggestion,
    Point,
    PriceHistoryPoint,
    SeriesPoint,
)
from app.services.analytics import competitor_stats_stmt, result_date_expr, us_bidder_ids
from app.services.normalise import normalise_bidder_name

router = APIRouter(prefix="/competitors", tags=["competitors"])
IST_MIN = datetime(1970, 1, 1, tzinfo=IST)


def _item(r: Any) -> CompetitorListItem:
    b: Bidder = r[0]
    return CompetitorListItem(
        id=b.id, name=b.name, aliases=list(b.aliases or []), state=b.state, is_us=b.is_us, watched=b.watched,
        participated=r.participated, wins=r.wins, win_rate=(r.wins / r.participated) if r.participated else 0.0,
        avg_discount_pct=round(float(r.avg_discount), 2) if r.avg_discount is not None else None,
        states_active=r.states_active, last_seen=r.last_seen, is_demo=b.is_demo,
    )


SORTS = {
    "wins": literal_column("wins").desc(),
    "participated": literal_column("participated").desc(),
    "win_rate": (func.count(BidResult.id).filter(BidResult.is_winner) * 1.0 / func.nullif(func.count(BidResult.id), 0)).desc().nulls_last(),
    "discount": literal_column("avg_discount").desc().nulls_last(),
    "last_seen": literal_column("last_seen").desc().nulls_last(),
    "name": Bidder.name.asc(),
}


@router.get("", response_model=Page[CompetitorListItem])
def list_competitors(
    user: CurrentUser,
    db: DB,
    q: str | None = None,
    include_us: bool = False,
    sort: str = "wins",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    stmt = competitor_stats_stmt(user.org_id)
    if not include_us:
        stmt = stmt.where(Bidder.is_us.is_(False))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where((func.lower(Bidder.name).like(like)) | (Bidder.normalised_name.like(like)) | func.array_to_string(Bidder.aliases, " ").ilike(like))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(SORTS.get(sort, SORTS["wins"]), Bidder.name).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_item(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/compare", response_model=CompareOut)
def compare(
    user: CurrentUser,
    db: DB,
    ids: Annotated[list[str], Query()],
    state: Annotated[list[str] | None, Query()] = None,
    buyer: uuid.UUID | None = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
) -> CompareOut:
    """Addendum A17: compare 2–3 bidders side by side (won/lost/disqualified, prices, common tenders)."""
    id_list = []
    for v in ids:
        for x in v.split(","):
            try:
                id_list.append(uuid.UUID(x))
            except ValueError:
                pass
    id_list = list(dict.fromkeys(id_list))
    if not 2 <= len(id_list) <= 3:
        raise ApiError(422, "Pick 2 or 3 bidders to compare", "validation_error")
    bidders = {b.id: b for b in db.scalars(select(Bidder).where(Bidder.id.in_(id_list), Bidder.org_id == user.org_id))}
    if len(bidders) != len(id_list):
        raise not_found("Competitor")
    rd = result_date_expr()
    conds: list[Any] = [BidResult.bidder_id.in_(id_list)]
    states = [x for s_ in (state or []) for x in s_.split(",") if x]
    if states:
        conds.append(Tender.state.in_(states))
    if buyer:
        conds.append(Tender.buyer_id == buyer)
    if from_:
        conds.append(rd >= datetime.combine(from_, datetime.min.time(), tzinfo=IST))
    if to:
        conds.append(rd < datetime.combine(to, datetime.max.time(), tzinfo=IST))
    if min_value is not None:
        conds.append(Tender.tender_value >= min_value)
    if max_value is not None:
        conds.append(Tender.tender_value <= max_value)
    rows = db.execute(select(BidResult, Tender, rd.label("rd")).join(Tender, Tender.id == BidResult.tender_id).where(*conds)).all()

    stats: dict[uuid.UUID, dict[str, Any]] = {i: {"participated": 0, "won": 0, "lost": 0, "disqualified": 0, "won_value": 0.0, "discounts": [], "ranks": [], "states": Counter()} for i in id_list}
    per_tender: dict[uuid.UUID, dict[uuid.UUID, BidResult]] = defaultdict(dict)
    tenders: dict[uuid.UUID, tuple[Tender, Any]] = {}
    for br, t, d in rows:
        st = stats[br.bidder_id]
        st["participated"] += 1
        if br.technical_status == "disqualified":
            st["disqualified"] += 1
        elif br.is_winner:
            st["won"] += 1
            st["won_value"] += float(br.awarded_value or br.quoted_price or 0)
        else:
            st["lost"] += 1
        if br.rank:
            st["ranks"].append(br.rank)
        if t.tender_value and br.quoted_price:
            st["discounts"].append((float(t.tender_value) - float(br.quoted_price)) / float(t.tender_value) * 100)
        if t.state:
            st["states"][t.state] += 1
        per_tender[t.id][br.bidder_id] = br
        tenders[t.id] = (t, d)
    out_bidders = []
    for i in id_list:
        st = stats[i]
        out_bidders.append(CompareBidder(
            id=i, name=bidders[i].name, is_us=bidders[i].is_us, participated=st["participated"], won=st["won"], lost=st["lost"],
            disqualified=st["disqualified"], win_rate=(st["won"] / st["participated"]) if st["participated"] else 0.0,
            won_value=st["won_value"], avg_discount_pct=round(sum(st["discounts"]) / len(st["discounts"]), 2) if st["discounts"] else None,
            avg_rank=round(sum(st["ranks"]) / len(st["ranks"]), 2) if st["ranks"] else None,
            top_states=[Point(label=k, value=v) for k, v in st["states"].most_common(5)],
        ))
    common = []
    for tid, by in per_tender.items():
        if len(by) < 2:
            continue
        t, d = tenders[tid]
        common.append(CompareTender(
            tender_id=t.id, tender_title=t.title, buyer=t.buyer.name if t.buyer else None, state=t.state, date=d,
            tender_value=float(t.tender_value) if t.tender_value else None,
            entries=[CompareEntry(bidder_id=b, rank=r.rank, quoted_price=float(r.quoted_price) if r.quoted_price else None,
                                  is_winner=r.is_winner, technical_status=r.technical_status) for b, r in by.items()],
        ))
    common.sort(key=lambda c: c.date or IST_MIN, reverse=True)
    return CompareOut(bidders=out_bidders, common=common[:100], common_count=len(common))


@router.get("/merge-suggestions", response_model=list[MergeSuggestion])
def merge_suggestions(user: CurrentUser, db: DB, threshold: float = 0.55) -> list[MergeSuggestion]:
    a, b = aliased(Bidder), aliased(Bidder)
    sim = func.similarity(a.normalised_name, b.normalised_name)
    rows = db.execute(
        select(a.id, a.name, b.id, b.name, sim)
        .where(a.org_id == user.org_id, b.org_id == user.org_id, a.id < b.id, a.is_us.is_(False), b.is_us.is_(False), sim >= threshold)
        .order_by(sim.desc())
        .limit(30)
    ).all()
    return [MergeSuggestion(a_id=r[0], a_name=r[1], b_id=r[2], b_name=r[3], similarity=round(float(r[4]), 3)) for r in rows]


@router.post("/merge", response_model=dict)
def merge(body: MergeIn, user: Manager, db: DB, request: Request) -> dict[str, Any]:
    target = db.get(Bidder, body.target_id)
    if target is None or target.org_id != user.org_id:
        raise not_found("Target competitor")
    if body.target_id in body.source_ids:
        raise ApiError(400, "The target cannot also be a source", "bad_request")
    aliases = set(target.aliases or [])
    merged = []
    for sid in body.source_ids:
        src = db.get(Bidder, sid)
        if src is None or src.org_id != user.org_id:
            raise not_found("Competitor")
        if src.is_us != target.is_us:
            raise ApiError(400, "Cannot merge Enertech with a competitor", "bad_request")
        db.execute(update(BidResult).where(BidResult.bidder_id == src.id).values(bidder_id=target.id))
        aliases.add(src.name)
        aliases.update(src.aliases or [])
        merged.append(src.name)
        db.delete(src)
    aliases.discard(target.name)
    target.aliases = sorted(aliases)
    audit(db, user, "competitors.merge", "bidder", target.id, {"merged": merged}, request)
    db.commit()
    return {"target_id": str(target.id), "merged": merged}


@router.patch("/{bidder_id}", response_model=dict)
def update_competitor(bidder_id: uuid.UUID, body: CompetitorUpdate, user: Manager, db: DB, request: Request) -> dict[str, Any]:
    b = db.get(Bidder, bidder_id)
    if b is None or b.org_id != user.org_id:
        raise not_found("Competitor")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(b, k, v)
    if "name" in data:
        b.normalised_name = normalise_bidder_name(b.name)
    audit(db, user, "competitors.update", "bidder", b.id, {"fields": sorted(data)}, request)
    db.commit()
    return {"ok": True}


@router.get("/{bidder_id}", response_model=CompetitorProfile)
def profile(bidder_id: uuid.UUID, user: CurrentUser, db: DB) -> CompetitorProfile:
    stats = db.execute(competitor_stats_stmt(user.org_id).where(Bidder.id == bidder_id)).first()
    if stats is None:
        raise not_found("Competitor")
    b: Bidder = stats[0]
    rd = result_date_expr()
    rows = db.execute(
        select(BidResult, Tender, rd.label("rd"))
        .join(Tender, Tender.id == BidResult.tender_id)
        .where(BidResult.bidder_id == b.id)
        .order_by(rd.desc().nulls_last())
    ).all()

    timeline: dict[str, dict[str, float]] = defaultdict(lambda: {"won": 0.0, "lost": 0.0})
    buyers: Counter[str] = Counter()
    states: Counter[str] = Counter()
    cats: Counter[str] = Counter()
    for br, t, d in rows:
        if d:
            timeline[d.astimezone(IST).strftime("%Y-%m")]["won" if br.is_winner else "lost"] += 1
        if t.buyer:
            buyers[t.buyer.name] += 1
        if t.state:
            states[t.state] += 1
        cats[t.category] += 1

    # Head-to-head vs Enertech: tenders where both bid.
    us_ids = us_bidder_ids(db, user.org_id)
    h2h: list[HeadToHead] = []
    summary = {"both_bid": 0, "they_won": 0, "we_won": 0, "other_won": 0, "avg_gap_pct": 0.0}
    if us_ids and not b.is_us:
        tender_ids = [t.id for _, t, _ in rows]
        ours = {r.tender_id: r for r in db.scalars(select(BidResult).where(BidResult.tender_id.in_(tender_ids), BidResult.bidder_id.in_(us_ids)))}
        gaps = []
        for br, t, d in rows:
            o = ours.get(t.id)
            if not o:
                continue
            winner = "them" if br.is_winner else ("us" if o.is_winner else "other")
            gap = None
            if br.quoted_price and o.quoted_price:
                gap = round((float(o.quoted_price) - float(br.quoted_price)) / float(br.quoted_price) * 100, 2)
                gaps.append(gap)
            h2h.append(HeadToHead(tender_id=t.id, tender_title=t.title, date=d, their_rank=br.rank,
                                  their_price=float(br.quoted_price) if br.quoted_price else None, our_rank=o.rank,
                                  our_price=float(o.quoted_price) if o.quoted_price else None, winner=winner, gap_pct=gap))
            summary["both_bid"] += 1
            summary[{"them": "they_won", "us": "we_won", "other": "other_won"}[winner]] += 1
        summary["avg_gap_pct"] = round(sum(gaps) / len(gaps), 2) if gaps else 0.0

    # Price history per BOQ item (unit price = quoted / qty of the main item).
    ex = {e.tender_id: e for e in db.scalars(select(ExtractedFields).where(ExtractedFields.tender_id.in_([t.id for _, t, _ in rows])))} if rows else {}
    ph: list[PriceHistoryPoint] = []
    for br, t, d in rows:
        e = ex.get(t.id)
        if not e or not e.boq_items or not br.quoted_price:
            continue
        main = e.boq_items[0]
        qty = float(main.get("qty") or 0)
        if qty > 0:
            ph.append(PriceHistoryPoint(item=main.get("item", "?"), date=d, unit_price=round(float(br.quoted_price) / qty, 2), rank=br.rank, tender_id=t.id))

    recent = [
        CompetitorRecentResult(tender_id=t.id, tender_title=t.title, buyer=t.buyer.name if t.buyer else None, date=d, rank=br.rank,
                               quoted_price=float(br.quoted_price) if br.quoted_price else None, is_winner=br.is_winner)
        for br, t, d in rows[:25]
    ]
    return CompetitorProfile(
        id=b.id, name=b.name, normalised_name=b.normalised_name, aliases=list(b.aliases or []), gstin=b.gstin, state=b.state,
        is_us=b.is_us, watched=b.watched, notes=b.notes, is_demo=b.is_demo, participated=stats.participated, wins=stats.wins,
        win_rate=(stats.wins / stats.participated) if stats.participated else 0.0,
        avg_discount_pct=round(float(stats.avg_discount), 2) if stats.avg_discount is not None else None,
        total_won_value=float(stats.won_value or 0),
        timeline=[SeriesPoint(period=k, values=v) for k, v in sorted(timeline.items())],
        head_to_head=h2h[:50], h2h_summary=summary,
        top_buyers=[Point(label=k, value=v) for k, v in buyers.most_common(8)],
        states=[Point(label=k, value=v) for k, v in states.most_common(12)],
        categories=[Point(label=k, value=v) for k, v in cats.most_common()],
        price_history=sorted(ph, key=lambda p: (p.item, p.date or IST_MIN)),
        recent=recent,
    )

