"""Agency websites (Phase 2): JREDA, SECI, UPNEDA and custom sources added on the Sources page.

One request per run for the list page (plus robots.txt). Only open tenders that match the keyword dictionary
are stored. A row that names a GeM bid we already hold (SECI lists its GeM bids too) is not stored twice.
"""

from __future__ import annotations

import traceback
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import CrawlRun, SourcePortal, Tender, TenderDocument
from app.scrapers.html_list import UPNEDA_METHOD, HtmlListClient, ListRow, parse_table, parse_upneda, parse_with_selectors
from app.services import crawl_guard, settings_store
from app.services.crawl_gem import RunLog, _skip, close_expired, finish_run
from app.services.crawl_guard import BudgetExceeded, CrawlStopped
from app.services.ingest import find_or_create_buyer, upsert_tender
from app.services.relevance import score_text

# Buyer names for the built-in agencies (custom sources use the source name).
BUYERS = {
    "seci": ("Solar Energy Corporation of India Ltd (SECI)", "Ministry of New and Renewable Energy"),
    "jreda": ("Jharkhand Renewable Energy Development Agency (JREDA)", "Jharkhand"),
    "upneda": ("UP New and Renewable Energy Development Agency (UPNEDA)", "Uttar Pradesh"),
}
UNDATED_MAX_AGE = timedelta(days=60)  # rows without a closing date: only if published recently (or undated)


def read_rows(portal: SourcePortal, client: HtmlListClient) -> list[ListRow]:
    cfg = portal.config or {}
    url = cfg.get("list_url") or portal.base_url
    if cfg.get("reader") == "upneda" or portal.code == "upneda":
        return parse_upneda(client.post_json(UPNEDA_METHOD, "{finyr:'0'}"))
    html = client.get(url)
    sel = cfg.get("selectors") or {}
    return parse_with_selectors(html, url, sel) if sel.get("row") and sel.get("title") else parse_table(html, url)


def is_open(row: ListRow, now: datetime) -> bool:
    if row.bid_end_at is not None:
        return row.bid_end_at > now
    return row.published_at is None or row.published_at > now - UNDATED_MAX_AGE


def known_gem_bid(db: Session, org_id: uuid.UUID, row: ListRow) -> bool:
    refs = [r for r in (row.ref_no, *row.other_refs) if r and r.upper().startswith("GEM/")]
    if not refs:
        return False
    return db.scalar(select(Tender.id).where(Tender.org_id == org_id, Tender.is_demo.is_(False),
                                             or_(Tender.ref_no.in_(refs), Tender.portal_tender_id.in_(refs))).limit(1)) is not None


def _description(row: ListRow) -> str | None:
    parts = [f"Tender reference: {row.ref_no}"] if row.ref_no else []
    if row.other_refs:
        parts.append("Also listed as: " + ", ".join(row.other_refs))
    if row.value_text:
        parts.append(f"Value: {row.value_text}")
    return "\n".join(parts) or None


def crawl_list(db: Session, portal: SourcePortal, client: HtmlListClient, log: RunLog) -> None:
    rows = read_rows(portal, client)
    if not rows:
        raise RuntimeError("No tender rows found on the page (the layout may have changed; check the source's link or selectors)")
    dictionary = settings_store.get_raw(db, portal.org_id, "keywords")
    now = datetime.now(IST)
    buyer_name, ministry = BUYERS.get(portal.code, (portal.name, None))
    stored = closed = skipped = dupes = 0
    seen: set[str] = set()
    for row in rows:
        if row.key in seen:
            continue
        seen.add(row.key)
        existing = db.scalar(select(Tender).where(Tender.portal_id == portal.id, Tender.portal_tender_id == row.key))
        if existing is None and not is_open(row, now):
            closed += 1
            continue
        score, tags = score_text(row.title, _description(row), dictionary)
        if score <= 0 and existing is None:
            skipped += 1
            continue
        if existing is None and known_gem_bid(db, portal.org_id, row):
            dupes += 1
            continue
        buyer = find_or_create_buyer(db, portal.org_id, buyer_name, ministry, None, portal.state)
        data: dict[str, Any] = {
            "ref_no": (row.ref_no or "")[:200] or None, "title": row.title[:2000], "description": _description(row),
            "published_at": row.published_at, "bid_end_at": row.bid_end_at, "buyer_id": buyer.id, "state": portal.state,
            "status": "open" if row.bid_end_at is None or row.bid_end_at > now else "closed",
            "source_url": row.link or (portal.config or {}).get("list_url") or portal.base_url,
            "relevance_score": max(score, existing.relevance_score or 0) if existing else score, "product_tags": tags[:10],
        }
        tender, created, _ = upsert_tender(db, portal, row.key, data)
        if row.link and row.link.lower().endswith(".pdf"):
            name = row.link.rsplit("/", 1)[-1][:300]
            if not db.scalar(select(TenderDocument.id).where(TenderDocument.tender_id == tender.id, TenderDocument.url == row.link)):
                db.add(TenderDocument(org_id=tender.org_id, tender_id=tender.id, name=name, kind="nit", url=row.link,
                                      text_extracted=False, is_demo=False))
        stored += 1
        if created:
            log.new += 1
        else:
            log.updated += 1
    db.commit()
    log(f"{len(seen)} tender(s) on the page: {stored} relevant saved/updated, {skipped} not relevant, {closed} already closed"
        + (f", {dupes} already held from GeM" if dupes else ""))


def run(db: Session, portal_id: uuid.UUID, run_id: uuid.UUID | None = None, client_factory: Any = HtmlListClient) -> CrawlRun:
    portal = db.get(SourcePortal, portal_id)
    if portal is None:
        raise ValueError("Unknown portal")
    now = datetime.now(IST)
    cr = db.get(CrawlRun, run_id) if run_id else None
    if cr is None:
        cr = CrawlRun(org_id=portal.org_id, portal_id=portal.id, started_at=now, status="running", is_demo=False)
        db.add(cr)
    if cr.status == "stopped":
        return cr
    reason = crawl_guard.why_not_run(db, portal)
    if reason:
        return _skip(db, cr, reason)
    cr.started_at, cr.status = now, "running"
    db.commit()
    log = RunLog()
    guard = crawl_guard.Guard(db, portal, cr.id)
    status = "success"
    error: BaseException | None = None
    try:
        with client_factory(portal.base_url) as client:
            client.on_request = guard
            crawl_list(db, portal, client, log)
            n = close_expired(db, portal)
            if n:
                log(f"{n} tender(s) passed their deadline and are now closed")
        log(f"Done: {log.new} new, {log.updated} updated, {guard.count} requests to {portal.name}")
    except (CrawlStopped, BudgetExceeded) as exc:
        db.rollback()
        error = exc
        status = "stopped" if isinstance(exc, CrawlStopped) else "partial"
        log(f"Stopped early: {exc}")
    except Exception as exc:  # noqa: BLE001 - record the failure on the Sources page
        db.rollback()
        error = exc
        status = "failed"
        log(f"Stopped: {exc}")
        log.lines.extend(traceback.format_exc().splitlines()[-6:])
        log.errors += 1
        if isinstance(exc, crawl_guard.CrawlBlocked):
            log(f"{portal.name} refused our requests: backing off for 6 hours (it resumes by itself)")
    return finish_run(db, cr.id, portal_id, status, log, error, guard.count)
