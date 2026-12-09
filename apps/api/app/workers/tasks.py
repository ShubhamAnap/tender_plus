from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import BidTracking, Notification, Tender
from app.services import alerts
from app.services.analytics import ACTIVE_STAGES
from app.services.email import render, send_email
from app.services.filters import items_for_ids
from app.workers.celery_app import celery_app


@celery_app.task(name="alerts.dispatch")
def dispatch(frequency: str) -> dict[str, int]:
    with SessionLocal() as db:
        return alerts.dispatch_all(db, frequency)


@celery_app.task(name="tracking.deadline_reminders")
def deadline_reminders() -> int:
    """Remind owners at 7/3/1 days before the deadline of tracked tenders (once per threshold)."""
    sent = 0
    now = datetime.now(IST)
    with SessionLocal() as db:
        rows = db.execute(
            select(BidTracking, Tender)
            .join(Tender, Tender.id == BidTracking.tender_id)
            .where(BidTracking.stage.in_(ACTIVE_STAGES), Tender.bid_end_at >= now, Tender.bid_end_at < now + timedelta(days=8))
        ).all()
        for tr, t in rows:
            days = (t.bid_end_at.astimezone(IST).date() - now.date()).days
            rem = dict(tr.reminders or {})
            thresholds = rem.get("days_before", [7, 3, 1])
            done = set(rem.get("sent", []))
            if days not in thresholds or days in done or not tr.owner:
                continue
            item = items_for_ids(db, [t.id])[t.id]
            try:
                send_email([tr.owner.email], f"{days} day(s) left: {t.title[:70]}",
                           render("deadline_reminder.html", subject="Deadline reminder", heading="Deadline reminder", demo=t.is_demo, tender=item, days=days, stage=tr.stage))
            except OSError:
                continue
            db.add(Notification(org_id=t.org_id, user_id=tr.owner.id, kind="deadline", title=f"{days} day(s) left to bid", body=t.title[:200], link=f"/tenders/{t.id}"))
            rem["sent"] = sorted(done | {days})
            tr.reminders = rem
            sent += 1
        db.commit()
    return sent
