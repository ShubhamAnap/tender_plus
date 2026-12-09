from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import BidTracking, Tender, User

DEFAULT_CHECKLIST = [
    {"key": "emd_paid", "label": "EMD paid / exemption proof", "done": False},
    {"key": "docs_ready", "label": "Documents ready (GST, PAN, turnover)", "done": False},
    {"key": "oem_auth", "label": "OEM authorisation", "done": False},
    {"key": "tech_compliance", "label": "Technical compliance sheet", "done": False},
    {"key": "price_bid", "label": "Price bid prepared", "done": False},
    {"key": "dsc", "label": "DSC ready", "done": False},
]
DEFAULT_REMINDERS = {"days_before": [7, 3, 1], "sent": []}


def create_tracking(db: Session, t: Tender, user: User, stage: str = "identified", owner_id: uuid.UUID | None = None) -> BidTracking:
    max_pos = db.scalar(select(func.max(BidTracking.position)).where(BidTracking.stage == stage)) or 0
    tr = BidTracking(
        tender_id=t.id,
        org_id=t.org_id,
        stage=stage,
        position=max_pos + 1000,
        owner_user_id=owner_id or user.id,
        checklist=[dict(c) for c in DEFAULT_CHECKLIST],
        reminders=dict(DEFAULT_REMINDERS),
        is_demo=t.is_demo,
    )
    db.add(tr)
    db.flush()
    return tr
