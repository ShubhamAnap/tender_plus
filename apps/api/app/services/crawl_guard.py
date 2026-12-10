"""Crawl safety (plan §7.10): global pause, stop a running crawl, cool-down after a portal refuses us,
a daily request cap per portal, and an admin alert when a portal goes down.

Portal-side state lives in `source_portal.config`:
  cooldown_until (ISO), cooldown_reason, requests_day ("YYYY-MM-DD"), requests_today (int).
The global switch is the "scraping" setting: {"paused": bool, "paused_by", "paused_at", "daily_request_cap"}.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.core.db import SessionLocal
from app.models import CrawlRun, Notification, SourcePortal, User
from app.services import settings_store

COOLDOWN = timedelta(hours=6)
DEFAULT_DAILY_CAP = 3000
STOP_CHECK_EVERY = 20  # requests between "was Stop pressed?" checks


class CrawlBlocked(RuntimeError):
    """The portal refused us (HTTP 403/429 that a retry did not fix): back off for hours, do not hammer it."""


class CrawlStopped(RuntimeError):
    """Someone pressed Stop (or Pause all) while the crawl was running."""


class BudgetExceeded(RuntimeError):
    """Today's request cap for this portal is used up."""


GUARD_ERRORS = (CrawlBlocked, CrawlStopped, BudgetExceeded)


def scraping_settings(db: Session, org_id: Any) -> dict[str, Any]:
    return settings_store.get_raw(db, org_id, "scraping")


def daily_cap(db: Session, org_id: Any) -> int:
    try:
        return max(100, int(scraping_settings(db, org_id).get("daily_request_cap") or DEFAULT_DAILY_CAP))
    except (TypeError, ValueError):
        return DEFAULT_DAILY_CAP


def cooldown_until(portal: SourcePortal) -> datetime | None:
    raw = (portal.config or {}).get("cooldown_until")
    if not raw:
        return None
    try:
        until = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return until if until > datetime.now(IST) else None


def requests_today(portal: SourcePortal) -> int:
    cfg = portal.config or {}
    return int(cfg.get("requests_today") or 0) if cfg.get("requests_day") == datetime.now(IST).date().isoformat() else 0


def why_not_run(db: Session, portal: SourcePortal) -> str | None:
    """None if the portal may be crawled now; otherwise a sentence for the run log / the user."""
    s = scraping_settings(db, portal.org_id)
    if s.get("paused"):
        by = f" by {s['paused_by']}" if s.get("paused_by") else ""
        return f"Scraping is paused{by} (Sources → Resume all)."
    if not portal.enabled:
        return f"{portal.name} is switched off on the Sources page."
    until = cooldown_until(portal)
    if until:
        reason = (portal.config or {}).get("cooldown_reason") or "the portal refused our requests"
        return f"{portal.name} is cooling down until {until:%d %b %H:%M} IST because {reason}. It resumes by itself."
    cap = daily_cap(db, portal.org_id)
    if requests_today(portal) >= cap:
        return f"Today's limit of {cap} requests to {portal.name} is used up; it continues tomorrow."
    return None


class Guard:
    """Passed to a portal client as `on_request`: counts requests against the daily cap and checks for Stop."""

    def __init__(self, db: Session, portal: SourcePortal, run_id: Any) -> None:
        self.portal_id = portal.id
        self.run_id = run_id
        self.cap = daily_cap(db, portal.org_id)
        self.used_before = requests_today(portal)
        self.count = 0

    def __call__(self) -> None:
        self.count += 1
        if self.used_before + self.count > self.cap:
            raise BudgetExceeded(f"daily limit of {self.cap} requests reached")
        if self.count % STOP_CHECK_EVERY == 0:
            self.check_stop()

    def check_stop(self) -> None:
        with SessionLocal() as s:  # a separate session: never touches the crawl's own transaction
            status = s.scalar(select(CrawlRun.status).where(CrawlRun.id == self.run_id))
            paused = False
            p = s.get(SourcePortal, self.portal_id)
            if p is not None:
                paused = bool(scraping_settings(s, p.org_id).get("paused"))
        if status == "stopping" or paused:
            raise CrawlStopped("stopped by a user" if status == "stopping" else "scraping was paused")


def record_requests(portal: SourcePortal, n: int) -> None:
    today = datetime.now(IST).date().isoformat()
    cfg = dict(portal.config or {})
    used = int(cfg.get("requests_today") or 0) if cfg.get("requests_day") == today else 0
    cfg["requests_day"], cfg["requests_today"] = today, used + n
    portal.config = cfg


def start_cooldown(db: Session, portal: SourcePortal, reason: str) -> datetime:
    until = datetime.now(IST) + COOLDOWN
    cfg = dict(portal.config or {})
    cfg["cooldown_until"], cfg["cooldown_reason"] = until.isoformat(), reason[:200]
    portal.config = cfg
    notify_admins(db, portal, f"{portal.name}: paused for 6 hours", f"The portal refused our requests ({reason[:150]}). "
                  f"TenderPulse backs off until {until:%d %b %H:%M} IST and then tries again by itself.")
    return until


def clear_cooldown(portal: SourcePortal) -> None:
    cfg = dict(portal.config or {})
    cfg.pop("cooldown_until", None)
    cfg.pop("cooldown_reason", None)
    portal.config = cfg


def notify_admins(db: Session, portal: SourcePortal, title: str, body: str) -> None:
    """In-app + e-mail to every active admin. E-mail problems never break a crawl."""
    admins = db.scalars(select(User).where(User.org_id == portal.org_id, User.role == "admin", User.is_active.is_(True))).all()
    for a in admins:
        db.add(Notification(org_id=portal.org_id, user_id=a.id, kind="system", title=title[:300], body=body, link="/sources", is_demo=False))
    if not admins:
        return
    try:
        from app.services.email import render, send_email

        send_email([a.email for a in admins], f"TenderPulse: {title}"[:150],
                   render("simple.html", subject=title, heading=title, demo=False, body=body))
    except Exception:  # noqa: BLE001
        pass


def finish(db: Session, portal: SourcePortal, status: str, exc: BaseException | None, requests: int, health: str) -> str:
    """Common end of a run: count requests, react to blocks, alert when a portal turns 'down'. Returns the health."""
    record_requests(portal, requests)
    if isinstance(exc, CrawlBlocked):
        start_cooldown(db, portal, str(exc))
        health = "down"
    if health == "down" and portal.health != "down" and not isinstance(exc, CrawlBlocked):
        notify_admins(db, portal, f"{portal.name} is down", f"The last two runs failed. Latest error: {exc or status}. "
                      "Check the run history on the Sources page.")
    if status == "success" and cooldown_until(portal) is None:
        clear_cooldown(portal)
    return health
