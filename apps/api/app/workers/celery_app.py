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
        # Default alert send times 09:00 and 17:00 IST (plan §7.12); already-sent tenders are never repeated.
        "daily-digest": {"task": "alerts.dispatch", "schedule": crontab(hour="9,17", minute=0), "args": ("daily_digest",)},
        "weekly-digest": {"task": "alerts.dispatch", "schedule": crontab(hour=8, minute=0, day_of_week="mon"), "args": ("weekly",)},
        "deadline-reminders": {"task": "tracking.deadline_reminders", "schedule": crontab(hour=8, minute=15)},
        # Portal crawls (scrapers/portals.yaml: GeM every 2 hours). Results and bid documents ride along.
        "crawl-gem": {"task": "crawl.scheduled", "schedule": crontab(minute=10, hour="*/2"), "args": ("gem",)},
    },
)

app = celery_app  # `celery -A app.workers.celery_app worker`
