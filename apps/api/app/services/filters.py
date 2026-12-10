"""Tender filtering shared by the explorer, Excel export, facets and the alert engine."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, and_, false, func, not_, or_, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import (
    BidResult,
    BidTracking,
    Corrigendum,
    KeywordProfile,
    SourcePortal,
    Tender,
    TenderDocument,
    TenderFavourite,
)
from app.schemas.tenders import BuyerMini, PortalMini, TenderFilters, TenderListItem

SORTS = {
    "deadline": (Tender.bid_end_at.asc().nulls_last(),),
    "-deadline": (Tender.bid_end_at.desc().nulls_last(),),
    "newest": (Tender.published_at.desc().nulls_last(),),
    "oldest": (Tender.published_at.asc().nulls_last(),),
    "value": (Tender.tender_value.desc().nulls_last(),),
    "-value": (Tender.tender_value.asc().nulls_last(),),
    "emd": (Tender.emd_amount.desc().nulls_last(),),
    "relevance": (Tender.relevance_score.desc(), Tender.bid_end_at.asc().nulls_last()),
    "title": (Tender.title.asc(),),
}


def _start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=IST)


def _end(d: date) -> datetime:
    return datetime.combine(d + timedelta(days=1), time.min, tzinfo=IST)


def keyword_condition(keyword: str, phrase_only: bool = False) -> Any:
    k = keyword.strip()
    like = or_(Tender.title.ilike(f"%{k}%"), Tender.description.ilike(f"%{k}%"))
    if phrase_only:
        return like
    return or_(Tender.search_vector.op("@@")(func.phraseto_tsquery("english", k)), like)


def keywords_condition(keywords: list[str], mode: str) -> Any | None:
    kws = [k for k in (k.strip() for k in keywords) if k]
    if not kws:
        return None
    conds = [keyword_condition(k, phrase_only=(mode == "phrase")) for k in kws]
    return and_(*conds) if mode == "all" else or_(*conds)


def tender_conditions(
    f: TenderFilters, org_id: uuid.UUID, skip: str | None = None, user_id: uuid.UUID | None = None
) -> list[Any]:
    """Return SQL conditions for the filters. `skip` drops one dimension (used for facet counts)."""
    now = datetime.now(IST)
    c: list[Any] = [Tender.org_id == org_id]
    # Addendum A8: list tabs
    if f.tab == "fresh":
        c.append(Tender.published_at >= now - timedelta(hours=24))
    elif f.tab == "live":
        c.append(and_(Tender.status == "open", Tender.bid_end_at >= now))
    elif f.tab == "archive":
        c.append(or_(Tender.status != "open", Tender.bid_end_at < now))
    elif f.tab == "favourite":
        c.append(
            select(TenderFavourite.id)
            .where(TenderFavourite.tender_id == Tender.id, TenderFavourite.user_id == user_id)
            .correlate_except(TenderFavourite)
            .exists()
            if user_id
            else false()
        )
    # Addendum A7
    if f.gem is not None:
        gem_ids = select(SourcePortal.id).where(SourcePortal.family == "gem")
        c.append(Tender.portal_id.in_(gem_ids) if f.gem else Tender.portal_id.not_in(gem_ids))
    if f.tender_type and skip != "tender_type":
        c.append(Tender.tender_type.in_(f.tender_type))
    if f.startup_exempt is not None:
        c.append(Tender.startup_exempt.is_(f.startup_exempt))
    if f.surety_bond is not None:
        c.append(Tender.surety_bond_allowed.is_(f.surety_bond))
    if f.q and f.q.strip():
        q = f.q.strip()
        c.append(
            or_(
                Tender.search_vector.op("@@")(func.websearch_to_tsquery("english", q)),
                Tender.title.ilike(f"%{q}%"),
                Tender.ref_no.ilike(f"%{q}%"),
            )
        )
    if f.keywords:
        kc = keywords_condition(f.keywords, "any" if f.match_mode == "query" else f.match_mode)
        if kc is not None:
            c.append(kc)
    for ex in f.exclude:
        if ex.strip():
            c.append(not_(keyword_condition(ex)))
    if f.state and skip != "state":
        c.append(Tender.state.in_(f.state))
    if f.district:
        c.append(Tender.district.in_(f.district))
    if f.portal and skip != "portal":
        c.append(Tender.portal_id.in_(select(SourcePortal.id).where(SourcePortal.code.in_(f.portal))))
    if f.buyer:
        ids = []
        for b in f.buyer:
            try:
                ids.append(uuid.UUID(b))
            except ValueError:
                continue
        c.append(Tender.buyer_id.in_(ids) if ids else false())
    if f.category and skip != "category":
        c.append(Tender.category.in_(f.category))
    if f.status and skip != "status":
        c.append(Tender.status.in_(f.status))
    if f.min_value is not None:
        c.append(Tender.tender_value >= f.min_value)
    if f.max_value is not None:
        c.append(Tender.tender_value <= f.max_value)
    if f.min_emd is not None:
        c.append(Tender.emd_amount >= f.min_emd)
    if f.max_emd is not None:
        c.append(or_(Tender.emd_amount <= f.max_emd, Tender.emd_amount.is_(None)))
    if f.msme_exempt is not None:
        c.append(Tender.emd_exempt_msme.is_(f.msme_exempt))
    if f.deadline_from:
        c.append(Tender.bid_end_at >= _start(f.deadline_from))
    if f.deadline_to:
        c.append(Tender.bid_end_at < _end(f.deadline_to))
    if f.published_from:
        c.append(Tender.published_at >= _start(f.published_from))
    if f.published_to:
        c.append(Tender.published_at < _end(f.published_to))
    if f.relevance_min is not None:
        c.append(Tender.relevance_score >= f.relevance_min)
    if f.hide_not_relevant:
        c.append(Tender.ai_relevant.is_not(False))
    if f.min_days_to_deadline is not None:
        c.append(Tender.bid_end_at >= now + timedelta(days=f.min_days_to_deadline))
    if f.tracked is not None:
        e = select(BidTracking.id).where(BidTracking.tender_id == Tender.id).correlate_except(BidTracking).exists()
        c.append(e if f.tracked else not_(e))
    if f.has_corrigendum is not None:
        e = select(Corrigendum.id).where(Corrigendum.tender_id == Tender.id).correlate_except(Corrigendum).exists()
        c.append(e if f.has_corrigendum else not_(e))
    if f.has_results is not None:
        e = select(BidResult.id).where(BidResult.tender_id == Tender.id).correlate_except(BidResult).exists()
        c.append(e if f.has_results else not_(e))
    if f.demo is not None:
        c.append(Tender.is_demo.is_(f.demo))
    return c


def _counts() -> tuple[Any, Any, Any]:
    corr = (
        select(func.count(Corrigendum.id))
        .where(Corrigendum.tender_id == Tender.id)
        .correlate(Tender)
        .scalar_subquery()
    )
    docs = (
        select(func.count(TenderDocument.id))
        .where(TenderDocument.tender_id == Tender.id)
        .correlate(Tender)
        .scalar_subquery()
    )
    res = (
        select(func.count(BidResult.id))
        .where(BidResult.tender_id == Tender.id)
        .correlate(Tender)
        .scalar_subquery()
    )
    return corr, docs, res


def list_statement(conds: list[Any], sort: str | None, user_id: uuid.UUID | None = None) -> Select[Any]:
    corr, docs, res = _counts()
    fav = (
        select(TenderFavourite.id)
        .where(TenderFavourite.tender_id == Tender.id, TenderFavourite.user_id == user_id)
        .correlate_except(TenderFavourite)
        .exists()
        if user_id
        else false()
    )
    stmt = (
        select(
            Tender,
            corr.label("corr"),
            docs.label("docs"),
            res.label("res"),
            BidTracking.id.label("tracking_id"),
            BidTracking.stage.label("stage"),
            fav.label("fav"),
        )
        .outerjoin(BidTracking, BidTracking.tender_id == Tender.id)
        .where(*conds)
    )
    order = SORTS.get(sort or "deadline", SORTS["deadline"])
    return stmt.order_by(*order, Tender.id)


def row_to_item(row: Any) -> TenderListItem:
    t: Tender = row[0]
    return TenderListItem(
        id=t.id,
        ref_no=t.ref_no,
        title=t.title,
        buyer=BuyerMini.model_validate(t.buyer) if t.buyer else None,
        portal=PortalMini.model_validate(t.portal),
        category=t.category,
        product_tags=list(t.product_tags or []),
        state=t.state,
        district=t.district,
        tender_value=float(t.tender_value) if t.tender_value is not None else None,
        emd_amount=float(t.emd_amount) if t.emd_amount is not None else None,
        emd_exempt_msme=t.emd_exempt_msme,
        published_at=t.published_at,
        bid_end_at=t.bid_end_at,
        status=t.status,
        relevance_score=t.relevance_score,
        ai_relevant=t.ai_relevant,
        ai_reason=t.ai_reason,
        corrigenda_count=row.corr or 0,
        docs_count=row.docs or 0,
        results_count=row.res or 0,
        tracking_id=row.tracking_id,
        tracked_stage=row.stage,
        tender_type=t.tender_type,
        startup_exempt=t.startup_exempt,
        surety_bond_allowed=t.surety_bond_allowed,
        is_favourite=bool(getattr(row, "fav", False)),
        source_url=t.source_url,
        last_verified_at=t.last_verified_at,
        is_demo=t.is_demo,
    )


def search_tenders(
    db: Session,
    f: TenderFilters,
    org_id: uuid.UUID,
    sort: str | None = "deadline",
    page: int = 1,
    page_size: int = 50,
    user_id: uuid.UUID | None = None,
) -> tuple[list[TenderListItem], int]:
    conds = tender_conditions(f, org_id, user_id=user_id)
    total = db.scalar(select(func.count()).select_from(Tender).where(*conds)) or 0
    stmt = list_statement(conds, sort, user_id).offset((page - 1) * page_size).limit(page_size)
    items = [row_to_item(r) for r in db.execute(stmt)]
    return items, total


def items_for_ids(db: Session, ids: list[uuid.UUID], user_id: uuid.UUID | None = None) -> dict[uuid.UUID, TenderListItem]:
    if not ids:
        return {}
    stmt = list_statement([Tender.id.in_(ids)], "deadline", user_id)
    return {r[0].id: row_to_item(r) for r in db.execute(stmt)}


def profile_to_filters(p: KeywordProfile | Any) -> TenderFilters:
    """Translate an alert profile (ORM row or ProfileBase) to explorer filters."""
    return TenderFilters(
        keywords=list(p.include_keywords or []),
        match_mode=p.match_mode or "any",
        exclude=list(p.exclude_keywords or []),
        state=list(p.states or []),
        portal=list(p.portals or []),
        buyer=list(p.buyers or []),
        category=list(p.categories or []),
        min_value=float(p.min_value) if p.min_value is not None else None,
        max_value=float(p.max_value) if p.max_value is not None else None,
        max_emd=float(p.max_emd) if p.max_emd is not None else None,
        min_days_to_deadline=p.min_days_to_deadline,
        hide_not_relevant=True,  # alerts never send tenders the AI check (or a user) marked not relevant
    )


def facet_counts(
    db: Session, f: TenderFilters, org_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> dict[str, list[tuple[str, str, int]]]:
    out: dict[str, list[tuple[str, str, int]]] = {}
    conds = tender_conditions(f, org_id, skip="portal", user_id=user_id)
    rows = db.execute(
        select(SourcePortal.code, SourcePortal.name, func.count(Tender.id))
        .join(Tender, Tender.portal_id == SourcePortal.id)
        .where(*conds)
        .group_by(SourcePortal.code, SourcePortal.name)
        .order_by(func.count(Tender.id).desc())
    ).all()
    out["portal"] = [(r[0], r[1], r[2]) for r in rows]
    for dim, col in (("state", Tender.state), ("category", Tender.category), ("status", Tender.status), ("tender_type", Tender.tender_type)):
        conds = tender_conditions(f, org_id, skip=dim, user_id=user_id)
        rows = db.execute(
            select(col, func.count(Tender.id))
            .where(*conds, col.is_not(None))
            .group_by(col)
            .order_by(func.count(Tender.id).desc())
        ).all()
        out[dim] = [(str(r[0]), (str(r[0]).upper() if r[0] == "pac" else str(r[0]).replace("_", " ").title()) if dim != "state" else r[0], r[1]) for r in rows]
    return out


__all__ = [
    "SORTS",
    "facet_counts",
    "items_for_ids",
    "keywords_condition",
    "list_statement",
    "profile_to_filters",
    "row_to_item",
    "search_tenders",
    "tender_conditions",
]
