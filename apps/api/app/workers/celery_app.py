"""Celery app + Beat schedule. Windows: run the worker with `-P solo`."""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

celery_app = Celery("tenderpulse", broker=get_settings().redis_url, backend=get_settings().redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=False,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # A GeM crawl can take over an hour; without this Redis would hand the same task to a second worker.
    broker_transport_options={"visibility_timeout": 4 * 3600},
    beat_schedule={
        "instant-alerts": {"task": "alerts.dispatch", "schedule": crontab(minute="*/10"), "args": ("instant",)},
        "hourly-alerts": {"task": "alerts.dispatch", "schedule": crontab(minute=5), "args": ("hourly",)},
        # Daily/weekly digests go out at each alert's own send times (default 09:00 and 17:00 IST, plan §7.12);
        # this checks every 15 minutes. Already-sent tenders are never repeated.
        "digest-slots": {"task": "alerts.dispatch_due", "schedule": crontab(minute="*/15")},
        "deadline-reminders": {"task": "tracking.deadline_reminders", "schedule": crontab(hour=8, minute=15)},
        # Portal crawls (scrapers/portals.yaml: GeM every 2 hours). Results and bid documents ride along.
        "crawl-gem": {"task": "crawl.scheduled", "schedule": crontab(minute=10, hour="*/2"), "args": ("gem",)},
        # State NIC portals (GePNIC): every 4 hours; each portal is walked organisation by organisation at ≤1 req/s.
        "crawl-gepnic": {"task": "crawl.scheduled", "schedule": crontab(minute=40, hour="1-23/4"), "args": ("gepnic",)},
        # Agency websites (JREDA, SECI, UPNEDA, custom sources): one list page each, twice a day.
        # Tender documents: download direct PDF links and read text (OCR for scans) — every 20 minutes, 30 at a time.
        "documents-pending": {"task": "documents.pending", "schedule": crontab(minute="5,25,45")},
        # AI key terms (OpenAI) for relevant open tenders with read documents; needs a key, respects the monthly budget.
        # AI relevance check of new keyword matches (25 per request, ≤100 per run); before digests go out.
        "ai-relevance": {"task": "ai.relevance_pending", "schedule": crontab(minute="7,22,37,52")},
        "ai-extract": {"task": "ai.extract_pending", "schedule": crontab(minute="15,45")},
        "crawl-agencies": {"task": "crawl.scheduled", "schedule": crontab(minute=10, hour="9,17"), "args": ("html_list",)},
    },
)

app = celery_app  # `celery -A app.workers.celery_app worker`
