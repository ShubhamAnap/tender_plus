from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select

from app.core.config import IST
from app.core.deps import DB, CurrentUser, Editor, audit
from app.core.errors import ApiError, not_found
from app.models import Bidder, ResultsQueueItem
from app.schemas.common import OkOut, Page, UserMini
from app.schemas.misc import BulkIdsIn, CaptureIn, ParsedRow, ParseOut, QueueAssignIn, QueueItemOut
from app.services.filters import items_for_ids
from app.services.normalise import normalise_bidder_name
from app.services.result_alerts import current_winner, notify_results
from app.services.results_parser import parse_result_html
from app.routers.results import save_results

router = APIRouter(prefix="/results-queue", tags=["results-queue"])
MAX_HTML = 5 * 1024 * 1024


def _get(db: DB, item_id: uuid.UUID, org_id: uuid.UUID) -> ResultsQueueItem:
    it = db.get(ResultsQueueItem, item_id)
    if it is None or it.org_id != org_id:
        raise not_found("Queue item")
    return it


@router.get("", response_model=Page[QueueItemOut])
def list_queue(
    user: CurrentUser,
    db: DB,
    status: str = "pending",
    assigned_to: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    conds = [ResultsQueueItem.org_id == user.org_id]
    if status != "all":
        conds.append(ResultsQueueItem.status == status)
    if assigned_to:
        conds.append(ResultsQueueItem.assigned_to == assigned_to)
    total = db.scalar(select(func.count(ResultsQueueItem.id)).where(*conds)) or 0
    rows = list(db.scalars(select(ResultsQueueItem).where(*conds).order_by(ResultsQueueItem.created_at.desc()).offset((page - 1) * page_size).limit(page_size)))
    tenders = items_for_ids(db, [r.tender_id for r in rows])
    items = [
        QueueItemOut(id=r.id, tender=tenders[r.tender_id], url=r.url, reason=r.reason, status=r.status,
                     assignee=UserMini.model_validate(r.assignee) if r.assignee else None, captured_at=r.captured_at,
                     created_at=r.created_at, is_demo=r.is_demo)
        for r in rows if r.tender_id in tenders
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/{item_id}/parse", response_model=ParseOut)
async def parse(
    item_id: uuid.UUID,
    user: Editor,
    db: DB,
    file: Annotated[UploadFile | None, File()] = None,
    html: Annotated[str | None, Form()] = None,
) -> ParseOut:
    """Upload a saved page (Ctrl+S) or paste HTML → parsed preview rows (nothing is saved yet)."""
    _get(db, item_id, user.org_id)
    raw = html
    if file is not None:
        data = await file.read(MAX_HTML + 1)
        if len(data) > MAX_HTML:
            raise ApiError(413, "File is larger than 5 MB", "too_large")
        raw = data.decode("utf-8", errors="replace")
    if not raw or not raw.strip():
        raise ApiError(422, "Upload a saved HTML page or paste the HTML", "validation_error")
    result = parse_result_html(raw)
    rows = []
    for r in result.rows:
        norm = normalise_bidder_name(r.bidder_name)
        match = db.scalar(select(Bidder).where(Bidder.org_id == user.org_id, Bidder.normalised_name == norm))
        if match is None:
            sim = func.similarity(Bidder.normalised_name, norm)
            match = db.scalar(select(Bidder).where(Bidder.org_id == user.org_id, sim > 0.6).order_by(sim.desc()).limit(1))
        rows.append(ParsedRow(rank=r.rank, bidder_name=r.bidder_name, quoted_price=r.quoted_price, technical_status=r.technical_status,
                              matched_bidder_id=match.id if match else None, matched_bidder_name=match.name if match else None))
    return ParseOut(rows=rows, warnings=result.warnings)


@router.post("/{item_id}/capture", response_model=dict)
def capture(item_id: uuid.UUID, body: CaptureIn, user: Editor, db: DB, request: Request) -> dict[str, Any]:
    """Save the reviewed rows as bid_result (source = queue) and close the queue item."""
    it = _get(db, item_id, user.org_id)
    if it.status != "pending":
        raise ApiError(409, "This item was already processed", "conflict")
    rows = [
        {"bidder_id": r.matched_bidder_id, "bidder_name": r.bidder_name, "rank": r.rank,
         "quoted_price": r.quoted_price, "technical_status": r.technical_status}
        for r in body.rows
    ]
    before = current_winner(db, it.tender.id)
    saved = save_results(db, it.tender, rows, "queue", body.awarded_value, datetime.now(IST), it.url)
    notify_results(db, it.tender, previous_winner=before)
    it.status = "captured"
    it.captured_at = datetime.now(IST)
    it.assigned_to = it.assigned_to or user.id
    audit(db, user, "results_queue.capture", "tender", it.tender_id, {"rows": len(saved)}, request)
    db.commit()
    return {"saved": len(saved), "tender_id": str(it.tender_id)}


@router.post("/{item_id}/skip", response_model=OkOut)
def skip(item_id: uuid.UUID, user: Editor, db: DB, request: Request) -> OkOut:
    it = _get(db, item_id, user.org_id)
    it.status = "skipped"
    audit(db, user, "results_queue.skip", "tender", it.tender_id, None, request)
    db.commit()
    return OkOut(message="Skipped")


@router.post("/bulk-skip", response_model=OkOut)
def bulk_skip(body: BulkIdsIn, user: Editor, db: DB, request: Request) -> OkOut:
    n = 0
    for i in body.ids:
        it = db.get(ResultsQueueItem, i)
        if it and it.org_id == user.org_id and it.status == "pending":
            it.status = "skipped"
            n += 1
    audit(db, user, "results_queue.bulk_skip", "results_queue_item", None, {"count": n}, request)
    db.commit()
    return OkOut(message=f"Skipped {n} item(s)")


@router.patch("/{item_id}", response_model=OkOut)
def assign(item_id: uuid.UUID, body: QueueAssignIn, user: Editor, db: DB) -> OkOut:
    it = _get(db, item_id, user.org_id)
    it.assigned_to = body.assigned_to
    db.commit()
    return OkOut(message="Assigned")
