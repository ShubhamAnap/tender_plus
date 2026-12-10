"""Saved views, notifications, lookups, global search and documents."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import func, or_, select, update

from app.core.config import IST
from app.core.deps import DB, CurrentUser, Editor
from app.core.errors import ApiError, not_found
from app.models import (
    Bidder,
    Notification,
    Organisation,
    ResultsQueueItem,
    SavedView,
    SourcePortal,
    Tender,
    TenderDocument,
    User,
)
from app.routers.tenders import document_bytes
from app.schemas.common import OkOut, UserMini
from app.schemas.misc import DocumentPageOut, DocumentTextOut, Lookups, NotificationPage, SavedViewIn, SavedViewOut, SearchHit
from app.services import documents
from app.services import settings_store as store

router = APIRouter(tags=["misc"])

STAGES = ["identified", "reviewing", "go", "no_go", "preparing", "submitted", "tech_eval", "fin_eval", "won", "lost", "cancelled"]


# ---------------------------------------------------------------- saved views


@router.get("/saved-views", response_model=list[SavedViewOut])
def list_views(user: CurrentUser, db: DB, page: str | None = None) -> list[SavedView]:
    stmt = select(SavedView).where(SavedView.user_id == user.id)
    if page:
        stmt = stmt.where(SavedView.page == page)
    return list(db.scalars(stmt.order_by(SavedView.created_at)))


@router.post("/saved-views", response_model=SavedViewOut, status_code=201)
def create_view(body: SavedViewIn, user: CurrentUser, db: DB) -> SavedView:
    if body.is_default:
        db.execute(update(SavedView).where(SavedView.user_id == user.id, SavedView.page == body.page).values(is_default=False))
    v = SavedView(org_id=user.org_id, user_id=user.id, **body.model_dump())
    db.add(v)
    db.commit()
    db.refresh(v)
    return v


@router.delete("/saved-views/{view_id}", response_model=OkOut)
def delete_view(view_id: uuid.UUID, user: CurrentUser, db: DB) -> OkOut:
    v = db.get(SavedView, view_id)
    if v is None or v.user_id != user.id:
        raise not_found("Saved view")
    db.delete(v)
    db.commit()
    return OkOut()


# ---------------------------------------------------------------- notifications


@router.get("/notifications", response_model=NotificationPage)
def notifications(
    user: CurrentUser,
    db: DB,
    kind: str | None = None,
    unread: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    conds = [Notification.user_id == user.id]
    if kind:
        conds.append(Notification.kind == kind)
    if unread:
        conds.append(Notification.read_at.is_(None))
    total = db.scalar(select(func.count(Notification.id)).where(*conds)) or 0
    unread_n = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0
    rows = db.scalars(select(Notification).where(*conds).order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": list(rows), "total": total, "unread": unread_n, "page": page, "page_size": page_size}


@router.post("/notifications/read-all", response_model=OkOut)
def read_all(user: CurrentUser, db: DB) -> OkOut:
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=datetime.now(IST)))
    db.commit()
    return OkOut()


@router.post("/notifications/{nid}/read", response_model=OkOut)
def read_one(nid: uuid.UUID, user: CurrentUser, db: DB) -> OkOut:
    n = db.get(Notification, nid)
    if n is None or n.user_id != user.id:
        raise not_found("Notification")
    n.read_at = n.read_at or datetime.now(IST)
    db.commit()
    return OkOut()


# ---------------------------------------------------------------- lookups & search


@router.get("/meta/lookups", response_model=Lookups)
def lookups(user: CurrentUser, db: DB) -> Lookups:
    portals = [
        {"id": str(p.id), "code": p.code, "name": p.name, "family": p.family, "state": p.state}
        for p in db.scalars(select(SourcePortal).where(SourcePortal.org_id == user.org_id).order_by(SourcePortal.name))
    ]
    states = [s for (s,) in db.execute(select(Tender.state).where(Tender.org_id == user.org_id, Tender.state.is_not(None)).distinct().order_by(Tender.state))]
    users = [UserMini.model_validate(u) for u in db.scalars(select(User).where(User.org_id == user.org_id, User.is_active.is_(True)).order_by(User.name))]
    dictionary = store.get_raw(db, user.org_id, "keywords")
    keywords = sorted({p["term"] for p in dictionary.get("products", [])} | {s for p in dictionary.get("products", []) for s in p.get("synonyms", [])}, key=str.lower)
    return Lookups(
        portals=portals,
        states=states,
        categories=["goods", "works", "services"],
        statuses=["open", "closed", "cancelled", "awarded", "retendered"],
        stages=STAGES,
        users=users,
        keywords=keywords,
        queue_pending=db.scalar(select(func.count(ResultsQueueItem.id)).where(ResultsQueueItem.org_id == user.org_id, ResultsQueueItem.status == "pending")) or 0,
        unread_notifications=db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0,
    )


@router.get("/meta/buyers", response_model=list[dict])
def buyers(user: CurrentUser, db: DB, q: str = "", ids: Annotated[list[str] | None, Query()] = None) -> list[dict[str, Any]]:
    stmt = select(Organisation).where(Organisation.org_id == user.org_id)
    id_list = []
    for v in ids or []:
        for x in v.split(","):
            try:
                id_list.append(uuid.UUID(x))
            except ValueError:
                pass
    if id_list:
        stmt = stmt.where(Organisation.id.in_(id_list))
    elif q:
        stmt = stmt.where(or_(Organisation.name.ilike(f"%{q}%"), Organisation.normalised_name.ilike(f"%{q.lower()}%")))
    rows = db.scalars(stmt.order_by(Organisation.name).limit(20))
    return [{"id": str(o.id), "name": o.name, "state": o.state, "type": o.type} for o in rows]


@router.get("/search", response_model=list[SearchHit])
def search(user: CurrentUser, db: DB, q: str = "") -> list[SearchHit]:
    q = q.strip()
    if len(q) < 2:
        return []
    hits: list[SearchHit] = []
    tq = or_(Tender.search_vector.op("@@")(func.websearch_to_tsquery("english", q)), Tender.title.ilike(f"%{q}%"), Tender.ref_no.ilike(f"%{q}%"))
    for t in db.scalars(select(Tender).where(Tender.org_id == user.org_id, tq).order_by(Tender.relevance_score.desc(), Tender.bid_end_at.desc()).limit(8)):
        hits.append(SearchHit(type="tender", id=t.id, title=t.title, subtitle=" · ".join(x for x in (t.ref_no, t.buyer.name if t.buyer else None) if x)))
    for b in db.scalars(select(Bidder).where(Bidder.org_id == user.org_id, or_(Bidder.name.ilike(f"%{q}%"), func.array_to_string(Bidder.aliases, " ").ilike(f"%{q}%"))).limit(5)):
        hits.append(SearchHit(type="competitor", id=b.id, title=b.name, subtitle="Enertech (us)" if b.is_us else b.state))
    for o in db.scalars(select(Organisation).where(Organisation.org_id == user.org_id, Organisation.name.ilike(f"%{q}%")).limit(5)):
        hits.append(SearchHit(type="buyer", id=o.id, title=o.name, subtitle=o.state))
    return hits


# ---------------------------------------------------------------- documents


@router.get("/documents/{doc_id}/file", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def document_file(doc_id: uuid.UUID, user: CurrentUser, db: DB, download: bool = False) -> Response:
    d = db.get(TenderDocument, doc_id)
    if d is None or d.org_id != user.org_id:
        raise not_found("Document")
    t = db.get(Tender, d.tender_id)
    assert t is not None
    data = document_bytes(d, t)
    if data is None:
        raise ApiError(404, "This document is only available on the portal. Open it there, or upload the PDF on this page.",
                       "document_not_stored")
    name = d.name if d.name.lower().endswith(".pdf") else d.name + ".pdf"
    name = re.sub(r'["\r\n]', "_", name)
    disp = "attachment" if download else "inline"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'{disp}; filename="{name}"'})


@router.get("/documents/{doc_id}/text", response_model=DocumentTextOut)
def document_text(doc_id: uuid.UUID, user: CurrentUser, db: DB) -> DocumentTextOut:
    """The text read from each page (OCR pages are marked)."""
    d = db.get(TenderDocument, doc_id)
    if d is None or d.org_id != user.org_id:
        raise not_found("Document")
    pages = documents.full_text(db, d.id)
    return DocumentTextOut(id=d.id, name=d.name, text_status=d.text_status, text_error=d.text_error, pages_total=d.pages,
                           ocr_pages=d.ocr_pages, pages=[DocumentPageOut(page_no=p.page_no, text=p.text, ocr=p.ocr) for p in pages])


@router.post("/documents/{doc_id}/reread", response_model=OkOut)
def reread_document(doc_id: uuid.UUID, user: Editor, db: DB) -> OkOut:
    """Read a stored document again (e.g. after OCR was installed)."""
    d = db.get(TenderDocument, doc_id)
    if d is None or d.org_id != user.org_id:
        raise not_found("Document")
    data = documents.read_file(d)
    if data is None:
        if not documents.downloadable(d.url):
            raise ApiError(409, "No stored file to read. Upload the PDF on the tender page.", "document_not_stored")
        d.text_status, d.text_error = "pending", None  # the next document job downloads it again
    else:
        documents.extract(db, d, data)
    db.commit()
    return OkOut()
