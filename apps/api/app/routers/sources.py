from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.core.config import IST
from app.core.deps import DB, Admin, CurrentUser, Manager, audit
from app.core.errors import ApiError, not_found
from app.models import CrawlRun, SourcePortal, Tender
from app.services.ingest import IMPLEMENTED_FAMILIES, ensure_portals
from app.schemas.misc import CrawlRunOut, ScrapingStatus, ScrapingUpdate, SelectorTestIn, SelectorTestOut, SourceCreate, SourceOut, SourceUpdate
from app.services import crawl_guard, settings_store

router = APIRouter(prefix="/sources", tags=["sources"])
USER_AGENT = "TenderPulseBot/1.0 (internal)"


def _get(db: DB, source_id: uuid.UUID, org_id: uuid.UUID) -> SourcePortal:
    s = db.get(SourcePortal, source_id)
    if s is None or s.org_id != org_id:
        raise not_found("Source")
    return s


@router.get("", response_model=list[SourceOut])
def list_sources(user: CurrentUser, db: DB) -> list[SourceOut]:
    ensure_portals(db, user.org_id)  # live databases are not seeded: load scrapers/portals.yaml on first view
    db.commit()
    week = datetime.now(IST) - timedelta(days=7)
    counts = dict(db.execute(select(Tender.portal_id, func.count(Tender.id)).where(Tender.org_id == user.org_id).group_by(Tender.portal_id)).all())
    recent = dict(
        db.execute(select(Tender.portal_id, func.count(Tender.id)).where(Tender.org_id == user.org_id, Tender.published_at >= week).group_by(Tender.portal_id)).all()
    )
    active = dict(db.execute(
        select(CrawlRun.portal_id, CrawlRun.status).where(CrawlRun.org_id == user.org_id, CrawlRun.status.in_(("queued", "running", "stopping")),
                                                          CrawlRun.started_at > datetime.now(IST) - timedelta(hours=4))
    ).all())
    out = []
    for s in db.scalars(select(SourcePortal).where(SourcePortal.org_id == user.org_id).order_by(SourcePortal.family, SourcePortal.name)):
        o = SourceOut.model_validate(s)
        o.config = {k: v for k, v in (s.config or {}).items() if k != "not_relevant"}  # can hold thousands of IDs
        o.cooldown_until = crawl_guard.cooldown_until(s)
        o.cooldown_reason = (s.config or {}).get("cooldown_reason") if o.cooldown_until else None
        o.requests_today = crawl_guard.requests_today(s)
        o.active_run = active.get(s.id)
        o.tenders_total = counts.get(s.id, 0)
        o.tenders_7d = recent.get(s.id, 0)
        out.append(o)
    return out


ACTIVE = ("queued", "running", "stopping")


def _status(db: DB, org_id: uuid.UUID) -> ScrapingStatus:
    v = settings_store.get_raw(db, org_id, "scraping")
    running = db.scalar(select(func.count(CrawlRun.id)).where(CrawlRun.org_id == org_id, CrawlRun.status.in_(ACTIVE),
                                                             CrawlRun.started_at > datetime.now(IST) - timedelta(hours=4))) or 0
    return ScrapingStatus(paused=bool(v.get("paused")), paused_by=v.get("paused_by") or None, paused_at=v.get("paused_at"),
                          daily_request_cap=crawl_guard.daily_cap(db, org_id), running=running)


@router.get("/scraping", response_model=ScrapingStatus)
def scraping_status(user: CurrentUser, db: DB) -> ScrapingStatus:
    return _status(db, user.org_id)


@router.post("/scraping/pause", response_model=ScrapingStatus)
def pause_all(user: Manager, db: DB, request: Request) -> ScrapingStatus:
    """Pause every portal: scheduled runs are skipped and running crawls stop within ~20 requests."""
    settings_store.update(db, user.org_id, "scraping", {"paused": True, "paused_by": user.email, "paused_at": datetime.now(IST).isoformat()})
    for run in db.scalars(select(CrawlRun).where(CrawlRun.org_id == user.org_id, CrawlRun.status.in_(ACTIVE))):
        _stop(run)
    audit(db, user, "sources.pause_all", "setting", "scraping", None, request)
    db.commit()
    return _status(db, user.org_id)


@router.post("/scraping/resume", response_model=ScrapingStatus)
def resume_all(user: Manager, db: DB, request: Request) -> ScrapingStatus:
    settings_store.update(db, user.org_id, "scraping", {"paused": False, "paused_by": "", "paused_at": None})
    audit(db, user, "sources.resume_all", "setting", "scraping", None, request)
    db.commit()
    return _status(db, user.org_id)


@router.patch("/scraping", response_model=ScrapingStatus)
def update_scraping(body: ScrapingUpdate, user: Admin, db: DB, request: Request) -> ScrapingStatus:
    settings_store.update(db, user.org_id, "scraping", {"daily_request_cap": body.daily_request_cap})
    audit(db, user, "sources.request_cap", "setting", "scraping", {"daily_request_cap": body.daily_request_cap}, request)
    db.commit()
    return _status(db, user.org_id)


def _stop(run: CrawlRun) -> None:
    now = datetime.now(IST)
    if run.status == "queued":
        run.status, run.finished_at = "stopped", now
        run.log = (run.log or "") + f"\n{now:%H:%M:%S} Stopped before it started"
    elif run.status == "running":
        run.status = "stopping"  # the crawler sees this within ~20 requests and stops cleanly
        run.log = (run.log or "") + f"\n{now:%H:%M:%S} Stop requested"


@router.post("/{source_id}/stop", response_model=CrawlRunOut | None)
def stop_run(source_id: uuid.UUID, user: Manager, db: DB, request: Request) -> CrawlRun | None:
    s = _get(db, source_id, user.org_id)
    run = db.scalar(select(CrawlRun).where(CrawlRun.portal_id == s.id, CrawlRun.status.in_(("queued", "running")))
                    .order_by(CrawlRun.started_at.desc()).limit(1))
    if run is None:
        return None
    _stop(run)
    audit(db, user, "sources.stop", "source_portal", s.id, None, request)
    db.commit()
    db.refresh(run)
    return run


@router.post("/{source_id}/clear-cooldown", response_model=SourceOut)
def clear_cooldown(source_id: uuid.UUID, user: Admin, db: DB, request: Request) -> SourcePortal:
    """End a 6-hour back-off early (after checking the portal works in a browser)."""
    s = _get(db, source_id, user.org_id)
    crawl_guard.clear_cooldown(s)
    audit(db, user, "sources.clear_cooldown", "source_portal", s.id, None, request)
    db.commit()
    db.refresh(s)
    return s


@router.patch("/{source_id}", response_model=SourceOut)
def update_source(source_id: uuid.UUID, body: SourceUpdate, user: Manager, db: DB, request: Request) -> SourcePortal:
    s = _get(db, source_id, user.org_id)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(s, k, v)
    audit(db, user, "sources.update", "source_portal", s.id, data, request)
    db.commit()
    db.refresh(s)
    return s


@router.post("", response_model=SourceOut, status_code=201)
def create_source(body: SourceCreate, user: Admin, db: DB, request: Request) -> SourcePortal:
    code = re.sub(r"[^a-z0-9]+", "_", body.name.lower()).strip("_")[:40]
    if db.scalar(select(SourcePortal).where(SourcePortal.code == code)):
        code = f"{code}_{uuid.uuid4().hex[:4]}"
    s = SourcePortal(
        org_id=user.org_id, code=code, name=body.name, family="html_list", base_url=body.base_url, state=body.state,
        enabled=False, schedule_cron=body.schedule_cron, health="ok", config={"selectors": body.selectors},
    )
    db.add(s)
    db.flush()
    audit(db, user, "sources.create", "source_portal", s.id, {"name": s.name, "url": s.base_url}, request)
    db.commit()
    db.refresh(s)
    return s


@router.post("/{source_id}/run", response_model=CrawlRunOut)
def run_now(source_id: uuid.UUID, user: Manager, db: DB, request: Request) -> CrawlRun:
    """Queue a real crawl for portals with a fetcher (GeM); other families record a 'skipped' run."""
    s = _get(db, source_id, user.org_id)
    now = datetime.now(IST)
    if s.family in IMPLEMENTED_FAMILIES:
        reason = crawl_guard.why_not_run(db, s)
        if reason:
            run = CrawlRun(org_id=s.org_id, portal_id=s.id, started_at=now, finished_at=now, status="skipped", items_new=0, items_updated=0,
                           errors=0, log=f"{now:%H:%M:%S} Run requested by {user.email}\nNot run: {reason}", is_demo=s.is_demo)
            db.add(run)
            db.commit()
            db.refresh(run)
            return run
        busy = db.scalar(
            select(CrawlRun).where(CrawlRun.portal_id == s.id, CrawlRun.status.in_(["queued", "running", "stopping"]), CrawlRun.started_at > now - timedelta(hours=3))
            .order_by(CrawlRun.started_at.desc()).limit(1)
        )
        if busy is not None:
            return busy  # one crawl per portal at a time (politeness)
        run = CrawlRun(org_id=s.org_id, portal_id=s.id, started_at=now, status="queued", items_new=0, items_updated=0, errors=0,
                       log=f"{now:%H:%M:%S} Run requested by {user.email}; waiting for the worker", is_demo=s.is_demo)
        db.add(run)
        audit(db, user, "sources.run", "source_portal", s.id, None, request)
        db.commit()
        try:
            from app.workers.celery_app import celery_app

            celery_app.send_task("crawl.portal", args=[str(s.id), str(run.id)])
        except Exception as exc:  # noqa: BLE001 - Redis/worker down: say so instead of a silent queue
            run.status, run.finished_at = "failed", datetime.now(IST)
            run.log += (
                f"\nCould not queue the job: {exc.__class__.__name__}: {str(exc)[:200]}"
                "\nCheck in Coolify that the tenderpulse-redis and worker containers are running (Redeploy starts them)."
            )
            db.commit()
        db.refresh(run)
        return run
    log_lines = [
        f"{now:%Y-%m-%d %H:%M:%S} Run requested by {user.email}",
        f"Portal: {s.name} ({s.family}) {s.base_url}",
        "No fetcher for this portal family yet (CPPP and agency websites are next in Phase 2) — nothing was fetched.",
    ]
    run = CrawlRun(
        org_id=s.org_id, portal_id=s.id, started_at=now, finished_at=now, status="skipped",
        items_new=0, items_updated=0, errors=0, log="\n".join(log_lines), is_demo=s.is_demo,
    )
    db.add(run)
    s.last_run_at = now
    s.last_status = "skipped"
    audit(db, user, "sources.run", "source_portal", s.id, None, request)
    db.commit()
    db.refresh(run)
    return run


@router.get("/{source_id}/runs", response_model=list[CrawlRunOut])
def runs(source_id: uuid.UUID, user: CurrentUser, db: DB) -> list[CrawlRun]:
    _get(db, source_id, user.org_id)
    return list(db.scalars(select(CrawlRun).where(CrawlRun.portal_id == source_id).order_by(CrawlRun.started_at.desc()).limit(50)))


@router.post("/test-selectors", response_model=SelectorTestOut)
def test_selectors(body: SelectorTestIn, user: Admin) -> SelectorTestOut:
    """Fetch one page politely and apply CSS selectors: {row, title, link, date, ...}."""
    row_sel = body.selectors.get("row")
    if not row_sel:
        raise ApiError(422, "A 'row' selector is required", "validation_error")
    try:
        with httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(body.url)
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        return SelectorTestOut(ok=False, count=0, sample=[], error=f"Could not fetch page: {exc}")
    soup = BeautifulSoup(resp.text, "lxml")
    try:
        rows = soup.select(row_sel)
    except Exception as exc:  # noqa: BLE001 - invalid selector syntax
        return SelectorTestOut(ok=False, count=0, sample=[], error=f"Invalid row selector: {exc}")
    sample: list[dict[str, str | None]] = []
    for r in rows[:10]:
        item: dict[str, str | None] = {}
        for field, sel in body.selectors.items():
            if field == "row":
                continue
            try:
                el = r.select_one(sel)
            except Exception:  # noqa: BLE001
                el = None
            if el is None:
                item[field] = None
            elif field in ("link", "url", "pdf"):
                href = el.get("href")
                item[field] = urljoin(str(resp.url), str(href)) if href else None
            else:
                item[field] = el.get_text(" ", strip=True)[:300]
        sample.append(item)
    return SelectorTestOut(ok=bool(rows), count=len(rows), sample=sample, error=None if rows else "The row selector matched nothing")


