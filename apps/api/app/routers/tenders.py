from __future__ import annotations

import io
import re
import uuid
import zipfile
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.core.config import IST, get_settings
from app.core.deps import DB, CurrentUser, Editor, audit
from app.core.errors import ApiError, not_found
from app.models import (
    AuditLog,
    BidResult,
    BidTracking,
    ExtractedFields,
    ResultsQueueItem,
    Tender,
    TenderDocument,
    TenderDuplicate,
    TenderFavourite,
    TenderNote,
    User,
)
from app.schemas.common import Page
from app.schemas.tenders import (
    EligibilityOut,
    AuditOut,
    BuyerOut,
    CorrigendumOut,
    DuplicateOut,
    ExtractedOut,
    ExtractedUpdate,
    FacetBucket,
    Facets,
    NoteIn,
    NoteOut,
    PortalMini,
    ResultRow,
    SimilarTender,
    TenderDetail,
    TenderDocumentOut,
    TenderFilters,
    TenderListItem,
    AssignIn,
    ShareIn,
    TrackIn,
    TrackingOut,
)
from app.services import ai_extract, documents
from app.services.export import Column, build_workbook, xlsx_filename
from app.services.filters import facet_counts, items_for_ids, list_statement, search_tenders, tender_conditions
from app.services.pdf import make_pdf
from app.services.tracking import create_tracking

router = APIRouter(prefix="/tenders", tags=["tenders"])


def _multi(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for v in values or []:
        out.extend(x.strip() for x in v.split(",") if x.strip())
    return out


def tender_filters(
    q: str | None = None,
    exclude: Annotated[list[str] | None, Query()] = None,
    keywords: Annotated[list[str] | None, Query()] = None,
    match_mode: str = "query",
    state: Annotated[list[str] | None, Query()] = None,
    district: Annotated[list[str] | None, Query()] = None,
    portal: Annotated[list[str] | None, Query()] = None,
    buyer: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
    status: Annotated[list[str] | None, Query()] = None,
    min_value: float | None = None,
    max_value: float | None = None,
    min_emd: float | None = None,
    max_emd: float | None = None,
    msme_exempt: bool | None = None,
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    relevance_min: int | None = None,
    hide_not_relevant: bool | None = None,
    tracked: bool | None = None,
    has_corrigendum: bool | None = None,
    has_results: bool | None = None,
    demo: bool | None = None,
    tab: str = "all",
    gem: bool | None = None,
    tender_type: Annotated[list[str] | None, Query()] = None,
    startup_exempt: bool | None = None,
    surety_bond: bool | None = None,
) -> TenderFilters:
    return TenderFilters(
        q=q,
        exclude=_multi(exclude),
        keywords=_multi(keywords),
        match_mode=match_mode if match_mode in ("any", "all", "phrase", "query") else "query",  # type: ignore[arg-type]
        state=_multi(state),
        district=_multi(district),
        portal=_multi(portal),
        buyer=_multi(buyer),
        category=_multi(category),
        status=_multi(status),
        min_value=min_value,
        max_value=max_value,
        min_emd=min_emd,
        max_emd=max_emd,
        msme_exempt=msme_exempt,
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        published_from=published_from,
        published_to=published_to,
        relevance_min=relevance_min,
        hide_not_relevant=hide_not_relevant,
        tracked=tracked,
        has_corrigendum=has_corrigendum,
        has_results=has_results,
        demo=demo,
        tab=tab if tab in ("all", "fresh", "live", "archive", "favourite") else "all",  # type: ignore[arg-type]
        gem=gem,
        tender_type=_multi(tender_type),
        startup_exempt=startup_exempt,
        surety_bond=surety_bond,
    )


Filters = Annotated[TenderFilters, Depends(tender_filters)]


@router.get("", response_model=Page[TenderListItem])
def list_tenders(
    user: CurrentUser,
    db: DB,
    f: Filters,
    sort: str = "deadline",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> dict[str, Any]:
    items, total = search_tenders(db, f, user.org_id, sort, page, page_size, user_id=user.id)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/facets", response_model=Facets)
def facets(user: CurrentUser, db: DB, f: Filters) -> Facets:
    raw = facet_counts(db, f, user.org_id, user.id)
    return Facets(**{k: [FacetBucket(value=v, label=lab, count=n) for v, lab, n in rows] for k, rows in raw.items()})


TENDER_COLUMNS = {
    "ref_no": Column("ref_no", "Ref no", 22),
    "title": Column("title", "Title", 60),
    "buyer": Column("buyer", "Buyer", 36, getter=lambda t: t.buyer.name if t.buyer else None),
    "portal": Column("portal", "Portal", 16, getter=lambda t: t.portal.name),
    "state": Column("state", "State", 16),
    "district": Column("district", "District", 16),
    "category": Column("category", "Category", 12),
    "tender_type": Column("tender_type", "Tender type", 12),
    "startup_exempt": Column("startup_exempt", "Startup exempt", 12, getter=lambda t: "Yes" if t.startup_exempt else "No"),
    "surety_bond_allowed": Column("surety_bond_allowed", "Surety bond", 12, getter=lambda t: "Yes" if t.surety_bond_allowed else "No"),
    "tender_value": Column("tender_value", "Tender value (₹)", 18, "inr"),
    "emd_amount": Column("emd_amount", "EMD (₹)", 14, "inr"),
    "emd_exempt_msme": Column("emd_exempt_msme", "MSME exempt", 12, getter=lambda t: "Yes" if t.emd_exempt_msme else "No"),
    "published_at": Column("published_at", "Published (IST)", 20, "date"),
    "bid_end_at": Column("bid_end_at", "Bid deadline (IST)", 20, "date"),
    "status": Column("status", "Status", 12),
    "relevance_score": Column("relevance_score", "Relevance", 10, "int"),
    "tracked_stage": Column("tracked_stage", "Tracker stage", 14),
    "source_url": Column("source_url", "Official link", 16, "link"),
    "is_demo": Column("is_demo", "Demo", 8, getter=lambda t: "DEMO" if t.is_demo else ""),
}
DEFAULT_EXPORT = ["ref_no", "title", "buyer", "portal", "state", "category", "tender_value", "emd_amount", "bid_end_at", "status", "relevance_score", "source_url", "is_demo"]


@router.get("/export.xlsx", response_class=Response, responses={200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}}})
def export_tenders(
    user: CurrentUser,
    db: DB,
    f: Filters,
    request: Request,
    sort: str = "deadline",
    columns: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=20000)] = 5000,
) -> Response:
    conds = tender_conditions(f, user.org_id, user_id=user.id)
    rows = db.execute(list_statement(conds, sort, user.id).limit(limit)).all()

    class _Row:
        def __init__(self, r: Any) -> None:
            self.t = r[0]
            self.tracked_stage = r.stage

        def __getattr__(self, k: str) -> Any:
            return getattr(self.t, k)

    cols = [TENDER_COLUMNS[c] for c in (_multi(columns) or DEFAULT_EXPORT) if c in TENDER_COLUMNS]
    data = build_workbook("Tenders", cols, (_Row(r) for r in rows), f.model_dump(mode="json") | {"sort": sort}, user.email)
    audit(db, user, "export.tenders", "tender", None, {"rows": len(rows), "filters": f.model_dump(mode="json", exclude_defaults=True)}, request)
    db.commit()
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{xlsx_filename("tenders")}"'},
    )


def _get_tender(db: DB, tender_id: uuid.UUID, org_id: uuid.UUID) -> Tender:
    t = db.get(Tender, tender_id)
    if t is None or t.org_id != org_id:
        raise not_found("Tender")
    return t


@router.get("/{tender_id}", response_model=TenderDetail)
def get_tender(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> TenderDetail:
    t = db.scalar(
        select(Tender)
        .options(selectinload(Tender.documents), selectinload(Tender.corrigenda), selectinload(Tender.results), selectinload(Tender.extracted))
        .where(Tender.id == tender_id, Tender.org_id == user.org_id)
    )
    if t is None:
        raise not_found("Tender")
    base = items_for_ids(db, [t.id], user.id)[t.id]
    l1 = next((r.quoted_price for r in t.results if r.rank == 1 and r.quoted_price), None)
    results = []
    for r in sorted(t.results, key=lambda r: (r.rank is None, r.rank or 0)):
        row = ResultRow.model_validate(r)
        if l1 and r.quoted_price is not None:
            row.pct_above_l1 = round((float(r.quoted_price) - float(l1)) / float(l1) * 100, 2)
        results.append(row)
    dup_rows = db.execute(
        select(TenderDuplicate, Tender)
        .join(Tender, or_(
            (TenderDuplicate.primary_id == tender_id) & (Tender.id == TenderDuplicate.duplicate_id),
            (TenderDuplicate.duplicate_id == tender_id) & (Tender.id == TenderDuplicate.primary_id),
        ))
    ).all()
    duplicates = [
        DuplicateOut(id=o.id, title=o.title, portal=PortalMini.model_validate(o.portal), source_url=o.source_url, reason=d.reason, similarity=d.similarity)
        for d, o in dup_rows
    ]
    queue_id = db.scalar(select(ResultsQueueItem.id).where(ResultsQueueItem.tender_id == t.id, ResultsQueueItem.status == "pending"))
    return TenderDetail(
        **base.model_dump(),
        portal_tender_id=t.portal_tender_id,
        description=t.description,
        buyer_full=BuyerOut.model_validate(t.buyer) if t.buyer else None,
        doc_fee=float(t.doc_fee) if t.doc_fee is not None else None,
        bid_start_at=t.bid_start_at,
        bid_open_at=t.bid_open_at,
        prebid_at=t.prebid_at,
        location=t.location,
        fetched_at=t.fetched_at,
        content_hash=t.content_hash,
        documents=[TenderDocumentOut.model_validate(d) for d in t.documents],
        corrigenda=[CorrigendumOut.model_validate(c) for c in t.corrigenda],
        extracted=ExtractedOut.model_validate(t.extracted) if t.extracted else None,
        results=results,
        duplicates=duplicates,
        tracking=TrackingOut.model_validate(t.tracking) if t.tracking else None,
        queue_item_id=queue_id,
        ra_number=t.ra_number,
        ra_end_at=t.ra_end_at,
        ra_url=f"https://bidplus.gem.gov.in/showradocumentPdf/{t.ra_portal_id}" if t.ra_portal_id else None,
    )


@router.get("/{tender_id}/similar", response_model=list[SimilarTender])
def similar(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> list[SimilarTender]:
    t = _get_tender(db, tender_id, user.org_id)
    conds = [Tender.org_id == user.org_id, Tender.id != t.id]
    same_buyer = Tender.buyer_id == t.buyer_id if t.buyer_id else None
    same_tags = Tender.product_tags.overlap(t.product_tags) if t.product_tags else None
    alt = [c for c in (same_buyer, same_tags) if c is not None]
    if not alt:
        return []
    has_res = select(func.count(BidResult.id)).where(BidResult.tender_id == Tender.id).correlate(Tender).scalar_subquery()
    rows = db.scalars(
        select(Tender).where(*conds, or_(*alt)).order_by(has_res.desc(), Tender.published_at.desc()).limit(12)
    ).all()
    out = []
    for s in rows:
        win = db.scalar(select(BidResult).where(BidResult.tender_id == s.id, BidResult.is_winner.is_(True)))
        reason = "Same buyer" if t.buyer_id and s.buyer_id == t.buyer_id else "Same product"
        if t.buyer_id and s.buyer_id == t.buyer_id and set(s.product_tags or []) & set(t.product_tags or []):
            reason = "Same buyer & product"
        out.append(SimilarTender(
            id=s.id, title=s.title, buyer=s.buyer.name if s.buyer else None, published_at=s.published_at,
            tender_value=float(s.tender_value) if s.tender_value is not None else None, status=s.status,
            winner=win.bidder.name if win else None,
            winning_price=float(win.quoted_price) if win and win.quoted_price is not None else None,
            reason=reason,
        ))
    return out


@router.post("/{tender_id}/track", response_model=TrackingOut)
def track(tender_id: uuid.UUID, body: TrackIn, user: Editor, db: DB, request: Request) -> BidTracking:
    t = _get_tender(db, tender_id, user.org_id)
    if t.tracking:
        return t.tracking
    tr = create_tracking(db, t, user, body.stage, body.owner_user_id)
    audit(db, user, "tracking.create", "tender", t.id, {"stage": tr.stage}, request)
    db.commit()
    db.refresh(tr)
    return tr


@router.post("/{tender_id}/extract", response_model=ExtractedOut)
def extract(tender_id: uuid.UUID, user: Editor, db: DB, request: Request, force: bool = False) -> ExtractedFields:
    """Read the key terms from this tender's document text with AI (OpenAI). `force` re-reads a verified one."""
    t = _get_tender(db, tender_id, user.org_id)
    try:
        ef = ai_extract.extract_tender(db, t, user_id=user.id, force=force)
    except ai_extract.AiError as exc:
        raise ApiError(exc.status, str(exc), exc.code) from exc
    audit(db, user, "extracted.ai", "tender", t.id, {"model": ef.model, "confidence": ef.confidence}, request)
    db.commit()
    db.refresh(ef)
    return ef


class RelevanceIn(BaseModel):
    relevant: bool | None  # None = clear the verdict (the AI may check it again)


@router.post("/{tender_id}/relevance", response_model=TenderListItem)
def set_relevance(tender_id: uuid.UUID, body: RelevanceIn, user: Editor, db: DB, request: Request) -> TenderListItem:
    """A user's verdict: relevant / not relevant for us. Not-relevant tenders are left out of alerts; the AI never overrides it."""
    from app.services import relevance_ai
    from app.services.relevance import combined_score

    t = _get_tender(db, tender_id, user.org_id)
    old = t.ai_relevant
    if body.relevant is None:
        t.ai_relevant = t.ai_score = t.ai_reason = t.ai_checked_at = None
        t.relevance_score = t.keyword_score if t.keyword_score is not None else combined_score(t.relevance_score, None, None)
    else:
        relevance_ai.set_by_user(db, t, body.relevant, user.name)
    audit(db, user, "tender.relevance", "tender", t.id, {"old": old, "new": body.relevant}, request)
    db.commit()
    return items_for_ids(db, [t.id], user.id)[t.id]


@router.get("/{tender_id}/eligibility", response_model=EligibilityOut)
def eligibility(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Pre-qualification criteria matched against the company profile (meet / fail / unsure per criterion)."""
    from app.services import eligibility as elig
    from app.services import settings_store

    t = _get_tender(db, tender_id, user.org_id)
    ef = db.scalar(select(ExtractedFields).where(ExtractedFields.tender_id == t.id))
    return elig.evaluate(ef, settings_store.get_raw(db, user.org_id, "company")).as_dict()


@router.patch("/{tender_id}/extracted", response_model=ExtractedOut)
def update_extracted(tender_id: uuid.UUID, body: ExtractedUpdate, user: Editor, db: DB, request: Request) -> ExtractedFields:
    t = _get_tender(db, tender_id, user.org_id)
    ex = t.extracted
    if ex is None:
        ex = ExtractedFields(tender_id=t.id, org_id=t.org_id, is_demo=t.is_demo, boq_items=[], key_dates={}, page_refs={})
        db.add(ex)
    data = body.model_dump(exclude_unset=True)
    verify = data.pop("verify", False)
    old = {k: getattr(ex, k) for k in data}
    for k, v in data.items():
        setattr(ex, k, v)
    if verify:
        ex.verified_by_user_id = user.id
        ex.verified_at = datetime.now(IST)
    audit(db, user, "extracted.update", "tender", t.id, {"fields": sorted(data), "verified": verify, "old": {k: str(v) for k, v in old.items()}}, request)
    db.commit()
    db.refresh(ex)
    return ex


@router.get("/{tender_id}/notes", response_model=list[NoteOut])
def notes(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> list[TenderNote]:
    _get_tender(db, tender_id, user.org_id)
    return list(db.scalars(select(TenderNote).where(TenderNote.tender_id == tender_id).order_by(TenderNote.created_at.desc())))


@router.post("/{tender_id}/notes", response_model=NoteOut, status_code=201)
def add_note(tender_id: uuid.UUID, body: NoteIn, user: Editor, db: DB) -> TenderNote:
    from app.models import Notification

    t = _get_tender(db, tender_id, user.org_id)
    handles = {h.lower() for h in re.findall(r"@([\w.\-]+)", body.body)}
    mentioned: list[User] = []
    if handles:
        for u in db.scalars(select(User).where(User.org_id == user.org_id, User.is_active.is_(True))):
            first = u.name.split()[0].lower()
            if first in handles or u.email.split("@")[0].lower() in handles:
                mentioned.append(u)
    note = TenderNote(tender_id=t.id, org_id=t.org_id, user_id=user.id, body=body.body, mentions=[str(u.id) for u in mentioned])
    db.add(note)
    for u in mentioned:
        if u.id != user.id:
            db.add(Notification(org_id=t.org_id, user_id=u.id, kind="system", title=f"{user.name} mentioned you", body=body.body[:200], link=f"/tenders/{t.id}?tab=activity"))
    db.commit()
    db.refresh(note)
    return note


@router.get("/{tender_id}/activity", response_model=list[AuditOut])
def activity(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> list[AuditLog]:
    _get_tender(db, tender_id, user.org_id)
    return list(
        db.scalars(select(AuditLog).where(AuditLog.entity_id == str(tender_id)).order_by(AuditLog.created_at.desc()).limit(100))
    )


@router.post("/{tender_id}/results-queue", response_model=dict)
def send_to_queue(tender_id: uuid.UUID, user: Editor, db: DB, request: Request) -> dict[str, Any]:
    t = _get_tender(db, tender_id, user.org_id)
    existing = db.scalar(select(ResultsQueueItem).where(ResultsQueueItem.tender_id == t.id, ResultsQueueItem.status == "pending"))
    if existing:
        return {"id": str(existing.id), "created": False}
    item = ResultsQueueItem(tender_id=t.id, org_id=t.org_id, url=t.source_url or t.portal.base_url, reason="captcha", is_demo=t.is_demo)
    db.add(item)
    db.flush()
    audit(db, user, "results_queue.add", "tender", t.id, None, request)
    db.commit()
    return {"id": str(item.id), "created": True}


def document_bytes(doc: TenderDocument, t: Tender) -> bytes | None:
    """The stored PDF; demo documents get a generated placeholder; None = only on the portal (open doc.url)."""
    stored = documents.read_file(doc)
    if stored is not None:
        return stored
    if not doc.is_demo:
        return None
    lines = [
        doc.name,
        f"Tender: {t.title[:90]}",
        f"Ref no: {t.ref_no or '-'}",
        f"Buyer: {t.buyer.name if t.buyer else '-'}",
        f"Portal: {t.portal.name}",
        f"Document type: {doc.kind.upper()}",
        "",
        "This is a DEMO placeholder document generated by TenderPulse.",
        "Real tender documents are downloaded from the official portal in Phase 1+.",
        f"Official link: {t.source_url}",
    ]
    if t.extracted and doc.kind == "boq":
        lines += ["", "Bill of quantities:"] + [f"  {i.get('item')}  -  {i.get('qty')} {i.get('unit', '')}" for i in t.extracted.boq_items]
    pages = [lines] + [[f"{doc.name} - page {p}", "", "Placeholder page."] for p in range(2, (doc.pages or 1) + 1)][:5]
    return make_pdf(pages)


@router.get("/{tender_id}/documents.zip", response_class=Response, responses={200: {"content": {"application/zip": {}}}})
def documents_zip(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    t = _get_tender(db, tender_id, user.org_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in t.documents:
            data = document_bytes(d, t)
            if data is None:
                continue
            name = re.sub(r"[^\w.\- ]+", "_", d.name)
            zf.writestr(name if name.lower().endswith(".pdf") else name + ".pdf", data)
    safe = re.sub(r"[^\w\-]+", "_", t.ref_no or str(t.id))[:60]
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{safe}_documents.zip"'})


UPLOAD_KINDS = {"nit", "boq", "corrigendum", "bid_doc", "other"}


@router.post("/{tender_id}/documents", response_model=TenderDocumentOut, status_code=201)
def upload_document(
    tender_id: uuid.UUID, request: Request, user: Editor, db: DB, background: BackgroundTasks,
    file: Annotated[UploadFile, File()], kind: Annotated[str, Form()] = "other",
) -> TenderDocumentOut:
    """Upload a tender PDF (e.g. downloaded from a state portal, where downloads need a CAPTCHA). Its text is read
    in the background: PDF text first, OCR for scanned pages."""
    t = _get_tender(db, tender_id, user.org_id)
    if kind not in UPLOAD_KINDS:
        raise ApiError(422, f"kind must be one of {', '.join(sorted(UPLOAD_KINDS))}", "validation_error")
    data = file.file.read(documents.MAX_BYTES + 1)
    if len(data) > documents.MAX_BYTES:
        raise ApiError(413, f"The file is larger than {documents.MAX_BYTES // (1024 * 1024)} MB", "file_too_large")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ApiError(422, "Only PDF files can be uploaded", "not_a_pdf")
    name = re.sub(r"[\\/:*?\"<>|]+", "_", (file.filename or "document.pdf").strip())[:300] or "document.pdf"
    doc = TenderDocument(org_id=t.org_id, tender_id=t.id, name=name, kind=kind, url="", size_bytes=len(data), is_demo=t.is_demo,
                         text_status="pending")
    db.add(doc)
    db.flush()
    documents.store(doc, data)
    audit(db, user, "document.upload", "tender", t.id, {"document": str(doc.id), "name": name, "bytes": len(data)}, request)
    db.commit()
    try:
        from app.workers.tasks import read_document

        read_document.apply_async(args=[str(doc.id)], retry=False)
    except Exception:  # noqa: BLE001 - no job queue (e.g. local dev without Redis): read it in this process
        background.add_task(_read_in_process, doc.id)
    return TenderDocumentOut.model_validate(doc)


def _read_in_process(doc_id: uuid.UUID) -> None:
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        doc = db.get(TenderDocument, doc_id)
        data = documents.read_file(doc) if doc else None
        if doc is not None and data is not None:
            documents.extract(db, doc, data)
            db.commit()


@router.get("/{tender_id}/export.xlsx", response_class=Response)
def export_one(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    t = _get_tender(db, tender_id, user.org_id)
    item = items_for_ids(db, [t.id])[t.id]
    rows = [{"field": k, "value": v} for k, v in [
        ("Title", t.title), ("Ref no", t.ref_no), ("Buyer", item.buyer.name if item.buyer else None), ("Portal", t.portal.name),
        ("State", t.state), ("Tender value (₹)", item.tender_value), ("EMD (₹)", item.emd_amount),
        ("Bid deadline (IST)", t.bid_end_at.astimezone(IST).strftime("%d %b %Y %I:%M %p") if t.bid_end_at else None),
        ("Status", t.status), ("Official link", t.source_url), ("Demo", "DEMO" if t.is_demo else ""),
    ]]
    results = [{"field": f"L{r.rank}" if r.rank else "Bidder", "value": f"{r.bidder.name} — {r.quoted_price}"} for r in t.results]
    data = build_workbook("Tender", [Column("field", "Field", 24), Column("value", "Value", 80)], rows + results, {"tender_id": str(t.id)}, user.email)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{xlsx_filename("tender")}"'})


# ---------------------------------------------------------------- addendum A8 / A11 / A19


@router.post("/{tender_id}/favourite", response_model=dict)
def favourite(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    t = _get_tender(db, tender_id, user.org_id)
    if not db.scalar(select(TenderFavourite).where(TenderFavourite.user_id == user.id, TenderFavourite.tender_id == t.id)):
        db.add(TenderFavourite(org_id=t.org_id, user_id=user.id, tender_id=t.id, is_demo=user.is_demo))
        db.commit()
    return {"is_favourite": True}


@router.delete("/{tender_id}/favourite", response_model=dict)
def unfavourite(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    fav = db.scalar(select(TenderFavourite).where(TenderFavourite.user_id == user.id, TenderFavourite.tender_id == tender_id))
    if fav:
        db.delete(fav)
        db.commit()
    return {"is_favourite": False}


@router.post("/{tender_id}/share", response_model=dict)
def share(tender_id: uuid.UUID, body: ShareIn, user: CurrentUser, db: DB, request: Request) -> dict[str, Any]:
    """E-mail a tender card to colleagues (addresses or user e-mails)."""
    from app.models import Notification
    from app.services.email import render, send_email

    t = _get_tender(db, tender_id, user.org_id)
    to = sorted({x.strip().lower() for x in body.to if "@" in x})
    if not to:
        raise ApiError(422, "Add at least one valid e-mail address", "validation_error")
    item = items_for_ids(db, [t.id])[t.id]
    subject = f"{user.name} shared a tender: {t.title[:80]}"
    html = render("share.html", subject=subject, heading="Shared tender", demo=t.is_demo, sender=user.name, message=body.message, t=item, matched=[])
    try:
        send_email(to, subject, html)
    except OSError as exc:
        raise ApiError(502, f"Could not send e-mail: {exc}", "smtp_error") from exc
    for u in db.scalars(select(User).where(User.org_id == user.org_id, func.lower(User.email).in_(to))):
        db.add(Notification(org_id=t.org_id, user_id=u.id, kind="system", title=f"{user.name} shared a tender with you", body=(body.message or t.title)[:300], link=f"/tenders/{t.id}"))
    audit(db, user, "tender.share", "tender", t.id, {"to": to}, request)
    db.commit()
    return {"sent_to": to}


@router.post("/{tender_id}/assign", response_model=TrackingOut)
def assign(tender_id: uuid.UUID, body: AssignIn, user: Editor, db: DB, request: Request) -> BidTracking:
    """Assign a tender to a user (tracks it if needed) and notify the assignee."""
    from app.models import Notification

    t = _get_tender(db, tender_id, user.org_id)
    assignee = db.get(User, body.user_id)
    if assignee is None or assignee.org_id != user.org_id or not assignee.is_active:
        raise not_found("User")
    tr = t.tracking or create_tracking(db, t, user, "identified", assignee.id)
    tr.owner_user_id = assignee.id
    if body.note:
        db.add(TenderNote(tender_id=t.id, org_id=t.org_id, user_id=user.id, body=f"Assigned to {assignee.name}: {body.note}", mentions=[str(assignee.id)]))
    if assignee.id != user.id:
        db.add(Notification(org_id=t.org_id, user_id=assignee.id, kind="system", title=f"{user.name} assigned you a tender", body=t.title[:300], link=f"/tenders/{t.id}"))
    audit(db, user, "tender.assign", "tender", t.id, {"to": assignee.email}, request)
    db.commit()
    db.refresh(tr)
    return tr


@router.get("/{tender_id}/export.pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def export_pdf(tender_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    from app.services.formatting import inr_full, ist

    t = _get_tender(db, tender_id, user.org_id)
    lines = [
        t.title[:95],
        f"Ref no: {t.ref_no or '-'}    Portal: {t.portal.name}",
        f"Buyer: {t.buyer.name if t.buyer else '-'}",
        f"State: {t.state or '-'}   District: {t.district or '-'}   Category: {t.category}   Type: {t.tender_type}",
        f"Tender value: {inr_full(t.tender_value).replace('₹', 'Rs ')}    EMD: {inr_full(t.emd_amount).replace('₹', 'Rs ')}"
        f"    MSME exempt: {'Yes' if t.emd_exempt_msme else 'No'}    Startup exempt: {'Yes' if t.startup_exempt else 'No'}",
        f"Published: {ist(t.published_at)}    Bid end: {ist(t.bid_end_at)}    Opening: {ist(t.bid_open_at)}",
        f"Status: {t.status}    Official link: {t.source_url}",
        "",
    ]
    if t.results:
        lines.append("Results:")
        for r in sorted(t.results, key=lambda r: (r.rank is None, r.rank or 0)):
            price = inr_full(r.quoted_price).replace("₹", "Rs ")
            lines.append(f"  {'L' + str(r.rank) if r.rank else '--'}  {r.bidder.name[:50]}  {price}{'  (winner)' if r.is_winner else ''}")
    if t.corrigenda:
        lines.append("")
        lines.append("Corrigenda:")
        for c in t.corrigenda:
            lines.append(f"  {ist(c.published_at)} - {c.title[:70]}")
    data = make_pdf([lines], watermark="DEMO DATA" if t.is_demo else "TenderPulse")
    safe = re.sub(r"[^\w\-]+", "_", t.ref_no or str(t.id))[:60]
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{safe}.pdf"'})
