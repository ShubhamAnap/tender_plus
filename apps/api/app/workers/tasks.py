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


@celery_app.task(name="alerts.dispatch_due")
def dispatch_due() -> dict[str, int]:
    with SessionLocal() as db:
        return alerts.dispatch_due(db)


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


# ---------------------------------------------------------------- crawls (GeM, state NIC portals)


@celery_app.task(name="crawl.portal", soft_time_limit=3 * 3600, time_limit=3 * 3600 + 120)
def crawl_portal(portal_id: str, run_id: str | None = None) -> dict[str, object]:
    """Run one portal's fetcher now (Sources → Run now, or the schedule)."""
    import uuid as _uuid

    from app.models import SourcePortal
    from app.services import crawl_gem, crawl_gepnic, crawl_html

    runners = {"gem": crawl_gem.run, "gepnic": crawl_gepnic.run, "html_list": crawl_html.run}
    with SessionLocal() as db:
        portal = db.get(SourcePortal, _uuid.UUID(portal_id))
        runner = runners.get(portal.family if portal else "", crawl_gem.run)
        cr = runner(db, _uuid.UUID(portal_id), _uuid.UUID(run_id) if run_id else None)
        return {"status": cr.status, "new": cr.items_new, "updated": cr.items_updated, "errors": cr.errors}


@celery_app.task(name="crawl.scheduled")
def crawl_scheduled(family: str = "gem") -> list[str]:
    """Beat entry: queue a crawl for every enabled portal of a family that is not already running."""
    from app.models import CrawlRun, SourcePortal
    from app.services.ingest import ensure_portals

    queued: list[str] = []
    now = datetime.now(IST)
    with SessionLocal() as db:
        ensure_portals(db)
        db.commit()
        from app.services import crawl_guard

        for p in db.scalars(select(SourcePortal).where(SourcePortal.family == family, SourcePortal.enabled.is_(True))):
            if crawl_guard.why_not_run(db, p):
                continue  # paused, cooling down after a block, or today's request cap used up
            busy = db.scalar(select(CrawlRun.id).where(CrawlRun.portal_id == p.id, CrawlRun.status.in_(["queued", "running", "stopping"]), CrawlRun.started_at > now - timedelta(hours=3)))
            if busy:
                continue
            cr = CrawlRun(org_id=p.org_id, portal_id=p.id, started_at=now, status="queued", log=f"{now:%H:%M:%S} Scheduled run", is_demo=False)
            db.add(cr)
            db.commit()
            crawl_portal.delay(str(p.id), str(cr.id))
            queued.append(p.code)
    return queued


@celery_app.task(name="documents.read", soft_time_limit=1800, time_limit=1900)
def read_document(document_id: str) -> str:
    """Read one stored document (uploaded on the tender page): text + OCR of scanned pages."""
    import uuid as _uuid

    from app.models import TenderDocument
    from app.services import documents

    with SessionLocal() as db:
        doc = db.get(TenderDocument, _uuid.UUID(document_id))
        if doc is None:
            return "missing"
        data = documents.read_file(doc)
        if data is None:
            doc.text_status, doc.text_error = "failed", "The stored file is missing; upload it again"
        else:
            documents.extract(db, doc, data)
        db.commit()
        return doc.text_status


@celery_app.task(name="documents.pending", soft_time_limit=1800, time_limit=1900)
def read_pending_documents() -> dict[str, int]:
    """Beat: download direct PDF links (agency sites) and read documents still waiting for text."""
    from app.services import documents

    with SessionLocal() as db:
        return documents.process_pending(db)


@celery_app.task(name="ai.extract_pending", soft_time_limit=1800, time_limit=1900)
def ai_extract_pending() -> dict[str, int]:
    """Beat: AI key terms for relevant open tenders whose documents have been read (only with a key + budget)."""
    from app.services import ai_extract

    with SessionLocal() as db:
        return ai_extract.extract_pending(db)


@celery_app.task(name="ai.relevance_pending", soft_time_limit=900, time_limit=960)
def ai_relevance_pending() -> dict[str, int]:
    """Beat: AI second opinion on newly stored keyword matches (needs a key; respects the monthly budget)."""
    from app.services import relevance_ai

    with SessionLocal() as db:
        return relevance_ai.check_pending(db)
