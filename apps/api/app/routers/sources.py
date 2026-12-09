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
from app.schemas.misc import CrawlRunOut, SelectorTestIn, SelectorTestOut, SourceCreate, SourceOut, SourceUpdate

router = APIRouter(prefix="/sources", tags=["sources"])
USER_AGENT = "TenderPulseBot/1.0 (internal)"


def _get(db: DB, source_id: uuid.UUID, org_id: uuid.UUID) -> SourcePortal:
    s = db.get(SourcePortal, source_id)
    if s is None or s.org_id != org_id:
        raise not_found("Source")
    return s


@router.get("", response_model=list[SourceOut])
def list_sources(user: CurrentUser, db: DB) -> list[SourceOut]:
    week = datetime.now(IST) - timedelta(days=7)
    counts = dict(db.execute(select(Tender.portal_id, func.count(Tender.id)).where(Tender.org_id == user.org_id).group_by(Tender.portal_id)).all())
    recent = dict(
        db.execute(select(Tender.portal_id, func.count(Tender.id)).where(Tender.org_id == user.org_id, Tender.published_at >= week).group_by(Tender.portal_id)).all()
    )
    out = []
    for s in db.scalars(select(SourcePortal).where(SourcePortal.org_id == user.org_id).order_by(SourcePortal.family, SourcePortal.name)):
        o = SourceOut.model_validate(s)
        o.tenders_total = counts.get(s.id, 0)
        o.tenders_7d = recent.get(s.id, 0)
        out.append(o)
    return out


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
    """Phase 0: records a crawl_run but does NOT scrape — spiders arrive in Phase 1/2."""
    s = _get(db, source_id, user.org_id)
    now = datetime.now(IST)
    log_lines = [
        f"{now:%Y-%m-%d %H:%M:%S} Run requested by {user.email}",
        f"Portal: {s.name} ({s.family}) {s.base_url}",
    ]
    if s.requires_india_ip:
        log_lines.append("Note: this portal requires an Indian IP (requires_india_ip=true).")
    log_lines.append("Phase 0: no spider is implemented for this family yet — nothing was fetched.")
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


