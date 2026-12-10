from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.config import IST
from app.core.deps import DB, CurrentUser, Editor, audit
from app.core.errors import ApiError, not_found
from app.models import Bidder, BidResult, Organisation, SourcePortal, Tender
from app.schemas.common import Page
from app.schemas.misc import ManualResultIn, ResultSummary
from app.services.export import Column, build_workbook, xlsx_filename
from app.services.normalise import normalise_bidder_name
from app.services.result_alerts import current_winner, notify_results


router = APIRouter(prefix="/results", tags=["results"])


def _summary_stmt(org_id: uuid.UUID) -> Any:
    agg = (
        select(
            BidResult.tender_id.label("tid"),
            func.count(BidResult.id).label("n"),
            func.max(BidResult.award_date).label("award_date"),
            func.max(BidResult.awarded_value).label("awarded"),
        )
        .group_by(BidResult.tender_id)
        .subquery()
    )
    l1 = aliased(BidResult)
    l2 = aliased(BidResult)
    us = aliased(BidResult)
    win = aliased(BidResult)
    b1 = aliased(Bidder)
    b2 = aliased(Bidder)
    bw = aliased(Bidder)
    us_bidders = select(Bidder.id).where(Bidder.is_us.is_(True))
    date_expr = func.coalesce(agg.c.award_date, Tender.bid_open_at, Tender.bid_end_at)
    stmt = (
        select(
            Tender, agg.c.n, date_expr.label("rdate"), agg.c.awarded,
            b1.id.label("l1_id"), b1.name.label("l1_name"), l1.quoted_price.label("l1_price"),
            b2.id.label("l2_id"), b2.name.label("l2_name"), l2.quoted_price.label("l2_price"), us.rank.label("our_rank"), us.quoted_price.label("our_price"),
            bw.name.label("winner"), win.awarded_value.label("win_awarded"),
        )
        .join(agg, agg.c.tid == Tender.id)
        .outerjoin(l1, (l1.tender_id == Tender.id) & (l1.rank == 1))
        .outerjoin(b1, b1.id == l1.bidder_id)
        .outerjoin(l2, (l2.tender_id == Tender.id) & (l2.rank == 2))
        .outerjoin(b2, b2.id == l2.bidder_id)
        .outerjoin(us, (us.tender_id == Tender.id) & us.bidder_id.in_(us_bidders))
        .outerjoin(win, (win.tender_id == Tender.id) & win.is_winner.is_(True))
        .outerjoin(bw, bw.id == win.bidder_id)
        .where(Tender.org_id == org_id)
    )
    return stmt, date_expr


def _filtered(
    org_id: uuid.UUID,
    q: str | None,
    bidder: uuid.UUID | None,
    buyer: uuid.UUID | None,
    state: list[str],
    portal: list[str],
    frm: date | None,
    to: date | None,
    we_bid: bool | None,
    category: list[str] | None = None,
    outcome: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
) -> tuple[Any, Any]:
    stmt, date_expr = _summary_stmt(org_id)
    if category:
        stmt = stmt.where(Tender.category.in_(category))
    if min_value is not None:
        stmt = stmt.where(Tender.tender_value >= min_value)
    if max_value is not None:
        stmt = stmt.where(Tender.tender_value <= max_value)
    if outcome in ("won", "lost", "disqualified"):
        # Outcome is relative to the chosen bidder, or to Enertech when no bidder is selected.
        who = BidResult.bidder_id == bidder if bidder else BidResult.bidder_id.in_(select(Bidder.id).where(Bidder.is_us.is_(True)))
        cond = {
            "won": BidResult.is_winner.is_(True),
            "lost": (BidResult.is_winner.is_(False)) & (BidResult.technical_status != "disqualified"),
            "disqualified": BidResult.technical_status == "disqualified",
        }[outcome]
        stmt = stmt.where(exists().where(BidResult.tender_id == Tender.id, who, cond))
    if q:
        stmt = stmt.where(or_(Tender.title.ilike(f"%{q}%"), Tender.ref_no.ilike(f"%{q}%"), Tender.product_tags.any(q)))
    if bidder:
        stmt = stmt.where(exists().where(BidResult.tender_id == Tender.id, BidResult.bidder_id == bidder))
    if buyer:
        stmt = stmt.where(Tender.buyer_id == buyer)
    if state:
        stmt = stmt.where(Tender.state.in_(state))
    if portal:
        stmt = stmt.where(Tender.portal_id.in_(select(SourcePortal.id).where(SourcePortal.code.in_(portal))))
    if frm:
        stmt = stmt.where(date_expr >= datetime.combine(frm, time.min, tzinfo=IST))
    if to:
        stmt = stmt.where(date_expr < datetime.combine(to + timedelta(days=1), time.min, tzinfo=IST))
    if we_bid is not None:
        e = exists().where(BidResult.tender_id == Tender.id, BidResult.bidder_id.in_(select(Bidder.id).where(Bidder.is_us.is_(True))))
        stmt = stmt.where(e if we_bid else ~e)
    return stmt, date_expr


def _row(r: Any) -> ResultSummary:
    t: Tender = r[0]
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return ResultSummary(
        tender_id=t.id, tender_title=t.title, ref_no=t.ref_no, buyer=t.buyer.name if t.buyer else None, state=t.state,
        portal=t.portal.name, tender_value=f(t.tender_value), result_date=r.rdate, bidders_count=r.n,
        l1_bidder_id=r.l1_id, l1_bidder=r.l1_name, l1_price=f(r.l1_price),
        l2_bidder_id=r.l2_id, l2_bidder=r.l2_name, l2_price=f(r.l2_price),
        our_rank=r.our_rank, our_price=f(r.our_price), awarded_value=f(r.win_awarded or r.awarded), winner=r.winner, is_demo=t.is_demo,
    )


def _split(v: list[str] | None) -> list[str]:
    return [x for s in (v or []) for x in s.split(",") if x]


@router.get("", response_model=Page[ResultSummary])
def list_results(
    user: CurrentUser,
    db: DB,
    q: str | None = None,
    bidder: uuid.UUID | None = None,
    buyer: uuid.UUID | None = None,
    state: Annotated[list[str] | None, Query()] = None,
    portal: Annotated[list[str] | None, Query()] = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    we_bid: bool | None = None,
    category: Annotated[list[str] | None, Query()] = None,
    outcome: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    sort: str = "date",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> dict[str, Any]:
    stmt, date_expr = _filtered(user.org_id, q, bidder, buyer, _split(state), _split(portal), from_, to, we_bid,
                                _split(category), outcome, min_value, max_value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = {
        "date": date_expr.desc().nulls_last(),
        "-date": date_expr.asc().nulls_last(),
        "value": Tender.tender_value.desc().nulls_last(),
    }.get(sort, date_expr.desc().nulls_last())
    if sort == "bidders":
        order = stmt.selected_columns[1].desc()
    rows = db.execute(stmt.order_by(order, Tender.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_row(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/export.xlsx", response_class=Response)
def export_results(
    user: CurrentUser,
    db: DB,
    request: Request,
    q: str | None = None,
    bidder: uuid.UUID | None = None,
    buyer: uuid.UUID | None = None,
    state: Annotated[list[str] | None, Query()] = None,
    portal: Annotated[list[str] | None, Query()] = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    we_bid: bool | None = None,
    category: Annotated[list[str] | None, Query()] = None,
    outcome: str | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
) -> Response:
    stmt, date_expr = _filtered(user.org_id, q, bidder, buyer, _split(state), _split(portal), from_, to, we_bid,
                                _split(category), outcome, min_value, max_value)
    rows = [_row(r) for r in db.execute(stmt.order_by(date_expr.desc().nulls_last()).limit(20000)).all()]
    cols = [
        Column("tender_title", "Tender", 60), Column("ref_no", "Ref no", 22), Column("buyer", "Buyer", 34),
        Column("state", "State", 14), Column("portal", "Portal", 14), Column("result_date", "Result date (IST)", 20, "date"),
        Column("tender_value", "Est. value (₹)", 18, "inr"), Column("bidders_count", "Bidders", 9, "int"),
        Column("l1_bidder", "L1 bidder", 30), Column("l1_price", "L1 price (₹)", 18, "inr"), 
        Column("l2_bidder", "L2 bidder", 30), Column("l2_price", "L2 price (₹)", 18, "inr"),
        Column("our_rank", "Our rank", 9, getter=lambda r: f"L{r.our_rank}" if r.our_rank else ""),
        Column("our_price", "Our price (₹)", 18, "inr"), Column("winner", "Winner", 30), Column("awarded_value", "Awarded (₹)", 18, "inr"),
        Column("is_demo", "Demo", 8, getter=lambda r: "DEMO" if r.is_demo else ""),
    ]
    filters = {"q": q, "bidder": str(bidder) if bidder else None, "buyer": str(buyer) if buyer else None, "state": _split(state),
               "portal": _split(portal), "from": str(from_) if from_ else None, "to": str(to) if to else None, "we_bid": we_bid}
    data = build_workbook("Results", cols, rows, filters, user.email, link_key=None)
    audit(db, user, "export.results", "bid_result", None, {"rows": len(rows)}, request)
    db.commit()
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{xlsx_filename("results")}"'})


def find_or_create_bidder(db: Session, org_id: uuid.UUID, name: str, is_demo: bool = False) -> Bidder:
    norm = normalise_bidder_name(name)
    b = db.scalar(select(Bidder).where(Bidder.org_id == org_id, Bidder.normalised_name == norm))
    if b is None:
        b = db.scalar(select(Bidder).where(Bidder.org_id == org_id, Bidder.aliases.any(name)))
    if b is None:
        b = Bidder(org_id=org_id, name=name.strip(), normalised_name=norm, aliases=[], is_demo=is_demo)
        db.add(b)
        db.flush()
    return b


def save_results(
    db: Session, tender: Tender, rows: list[dict[str, Any]], source: str, awarded_value: float | None,
    award_date: datetime | None, source_url: str | None, replace: bool = True,
) -> list[BidResult]:
    if replace:
        # delete in SQL: the tender.results relationship may be a stale cached list within this session
        db.flush()
        db.execute(delete(BidResult).where(BidResult.tender_id == tender.id))
        db.expire(tender, ["results"])
    saved = []
    winner_marked = any(r.get("is_winner") for r in rows)
    for r in rows:
        if r.get("bidder_id"):
            bidder = db.get(Bidder, r["bidder_id"])
            if bidder is None:
                raise not_found("Bidder")
        elif r.get("bidder_name"):
            bidder = find_or_create_bidder(db, tender.org_id, r["bidder_name"], tender.is_demo)
        else:
            raise ApiError(422, "Each row needs a bidder", "validation_error")
        is_winner = bool(r.get("is_winner")) if winner_marked else r.get("rank") == 1
        br = BidResult(
            tender_id=tender.id, org_id=tender.org_id, bidder_id=bidder.id, rank=r.get("rank"),
            quoted_price=r.get("quoted_price"), technical_status=r.get("technical_status") or "qualified",
            is_winner=is_winner, awarded_value=awarded_value if is_winner else None,
            award_date=award_date, source=source, source_url=source_url, is_demo=tender.is_demo,
        )
        db.add(br)
        saved.append(br)
    if tender.status in ("open", "closed"):
        tender.status = "awarded"
    db.flush()
    return saved


@router.post("", response_model=dict, status_code=201)
def add_results(body: ManualResultIn, user: Editor, db: DB, request: Request) -> dict[str, Any]:
    t = db.get(Tender, body.tender_id)
    if t is None or t.org_id != user.org_id:
        raise not_found("Tender")
    award_dt = datetime.combine(body.award_date, time(12), tzinfo=IST) if body.award_date else datetime.now(IST)
    before = current_winner(db, t.id)
    saved = save_results(db, t, [r.model_dump() for r in body.rows], "manual", body.awarded_value, award_dt, body.source_url, body.replace_existing)
    notify_results(db, t, previous_winner=before)
    audit(db, user, "results.manual", "tender", t.id, {"rows": len(saved)}, request)
    db.commit()
    return {"saved": len(saved)}


@router.get("/buyers", response_model=list[dict])
def result_buyers(user: CurrentUser, db: DB) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Organisation.id, Organisation.name)
        .where(Organisation.org_id == user.org_id, exists().where(Tender.buyer_id == Organisation.id, exists().where(BidResult.tender_id == Tender.id)))
        .order_by(Organisation.name)
    ).all()
    return [{"id": str(i), "name": n} for i, n in rows]
