from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from app.core.deps import DB, CurrentUser, Editor, audit
from app.core.errors import not_found
from app.models import BidTracking, Notification, Tender
from app.schemas.common import OkOut
from app.schemas.tenders import TrackingCard, TrackingOut, TrackingUpdate
from app.services.filters import items_for_ids

router = APIRouter(prefix="/tracking", tags=["tracking"])


@router.get("", response_model=list[TrackingCard])
def list_tracking(
    user: CurrentUser,
    db: DB,
    stage: Annotated[list[str] | None, Query()] = None,
    owner: uuid.UUID | None = None,
) -> list[TrackingCard]:
    stmt = select(BidTracking).join(Tender, Tender.id == BidTracking.tender_id).where(BidTracking.org_id == user.org_id)
    stages = [s for v in (stage or []) for s in v.split(",") if s]
    if stages:
        stmt = stmt.where(BidTracking.stage.in_(stages))
    if owner:
        stmt = stmt.where(BidTracking.owner_user_id == owner)
    rows = list(db.scalars(stmt.order_by(BidTracking.stage, BidTracking.position)))
    items = items_for_ids(db, [r.tender_id for r in rows])
    return [TrackingCard(**TrackingOut.model_validate(r).model_dump(), tender=items[r.tender_id]) for r in rows if r.tender_id in items]


def _get(db: DB, tracking_id: uuid.UUID, org_id: uuid.UUID) -> BidTracking:
    tr = db.get(BidTracking, tracking_id)
    if tr is None or tr.org_id != org_id:
        raise not_found("Tracking")
    return tr


@router.patch("/{tracking_id}", response_model=TrackingOut)
def update_tracking(tracking_id: uuid.UUID, body: TrackingUpdate, user: Editor, db: DB, request: Request) -> BidTracking:
    tr = _get(db, tracking_id, user.org_id)
    data = body.model_dump(exclude_unset=True)
    old_stage, old_owner = tr.stage, tr.owner_user_id
    for k, v in data.items():
        setattr(tr, k, v)
    if "checklist" in data and body.checklist is not None:
        tr.checklist = [c.model_dump() for c in body.checklist]
    details = {k: (str(v) if not isinstance(v, (list, dict, int, float, bool, type(None))) else v) for k, v in data.items() if k != "checklist"}
    if "stage" in data and data["stage"] != old_stage:
        details["from"] = old_stage
        audit(db, user, "tracking.stage", "tender", tr.tender_id, details, request)
    else:
        audit(db, user, "tracking.update", "tender", tr.tender_id, details, request)
    if "owner_user_id" in data and data["owner_user_id"] and data["owner_user_id"] != old_owner and data["owner_user_id"] != user.id:
        db.add(Notification(org_id=tr.org_id, user_id=data["owner_user_id"], kind="system",
                            title=f"{user.name} assigned you a tender", body=tr.tender.title[:200], link=f"/tenders/{tr.tender_id}"))
    db.commit()
    db.refresh(tr)
    return tr


@router.delete("/{tracking_id}", response_model=OkOut)
def untrack(tracking_id: uuid.UUID, user: Editor, db: DB, request: Request) -> OkOut:
    tr = _get(db, tracking_id, user.org_id)
    audit(db, user, "tracking.delete", "tender", tr.tender_id, {"stage": tr.stage}, request)
    db.delete(tr)
    db.commit()
    return OkOut(message="Tender removed from the tracker")
