"""State NIC portal crawl (Phase 2): organisations → their active tenders → details for the relevant ones.

Same rules as GeM: only tenders that match the keyword dictionary are stored; a tender whose title is only a
reference number is judged on its work description (one detail call). Tenders found not relevant are remembered
(by tender ID, until they close) so they are not looked up again.
"""

from __future__ import annotations

import traceback
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import BidTracking, Corrigendum, CrawlRun, ExtractedFields, SourcePortal, Tender, TenderDocument
from app.scrapers.gepnic import PAGE_SIZE, GepnicClient, GepnicError, NicDetails, NicTender, parse_details, row_to_tender
from app.services import settings_store
from app.services import crawl_guard
from app.services.crawl_gem import RunLog, _skip, close_expired, finish_run
from app.services.crawl_guard import BudgetExceeded, CrawlStopped
from app.services.ingest import find_or_create_buyer, upsert_tender
from app.services.relevance import score_text

MODEL = "gepnic-portal"
MAX_PAGES_PER_ORG = 40  # 2,000 active tenders per organisation
PROBE_LIMIT = 300  # detail look-ups per run for tenders whose title is only a reference number
DETAIL_LIMIT = 200  # detail calls per run for relevant tenders not read yet
RECHECK_TRACKED = timedelta(hours=12)  # tracked open tenders: re-read details (corrigenda, documents)
MAX_REMEMBERED = 20_000
ORG_FAILS_TO_STOP = 5


def _status(t: NicTender) -> str:
    return "open" if t.bid_end_at is None or t.bid_end_at > datetime.now(IST) else "closed"


def _list_data(portal: SourcePortal, nic: GepnicClient, t: NicTender, score: int, tags: list[str]) -> dict[str, Any]:
    return {
        "ref_no": t.tender_id, "title": t.title[:2000], "published_at": t.published_at, "bid_start_at": t.published_at,
        "bid_end_at": t.bid_end_at, "bid_open_at": t.bid_open_at, "status": _status(t), "source_url": nic.tender_url(t.work_item_id),
        "relevance_score": score, "product_tags": tags[:10], "state": portal.state,
    }


def _description(t: NicTender, d: NicDetails | None) -> str | None:
    parts = []
    if t.ref_no:
        parts.append(f"Tender reference: {t.ref_no}")
    if d and d.description and d.description.lower() != t.title.lower():
        parts.append(d.description)
    if d and d.product_category:
        parts.append(f"Product category: {d.product_category}")
    return "\n".join(parts) or None


def crawl_list(db: Session, portal: SourcePortal, nic: GepnicClient, log: RunLog) -> None:
    dictionary = settings_store.get_raw(db, portal.org_id, "keywords")
    orgs = nic.organisations()
    log(f"{len(orgs)} organisation(s) with active tenders on {portal.name}")
    now = datetime.now(IST)
    cfg = dict(portal.config or {})
    remembered: dict[str, str] = {k: v for k, v in (cfg.get("not_relevant") or {}).items() if v and v > now.isoformat()}
    seen: set[str] = set()
    probes = stored = skipped = 0
    fails = 0
    for org in orgs:
        offset, count = 0, None
        try:
            for _ in range(MAX_PAGES_PER_ORG):
                total, rows = nic.latest(org, offset)
                count = total if total is not None else count
                for row in rows:
                    t = row_to_tender(row)
                    if t is None or t.tender_id in seen:
                        continue
                    seen.add(t.tender_id)
                    if t.tender_id in remembered:
                        skipped += 1
                        continue
                    existing = db.scalar(select(Tender).where(Tender.portal_id == portal.id, Tender.portal_tender_id == t.tender_id))
                    score, tags = score_text(t.title, existing.description if existing else None, dictionary)
                    det: NicDetails | None = None
                    if score <= 0 and existing is None and not t.informative and probes < PROBE_LIMIT:
                        probes += 1
                        det = parse_details(nic.details(t.work_item_id), portal.state)
                        score, tags = score_text(t.title, _description(t, det), dictionary)
                    if score <= 0 and existing is None:
                        if t.informative or det is not None:  # judged — remember until it closes
                            remembered[t.tender_id] = (t.bid_end_at or now + timedelta(days=30)).isoformat()
                        skipped += 1
                        continue
                    buyer = find_or_create_buyer(db, portal.org_id, t.org or portal.name, None, None, portal.state)
                    data = _list_data(portal, nic, t, score, tags)
                    data["buyer_id"] = buyer.id
                    if existing is None or not existing.description:
                        data["description"] = _description(t, det)
                    tender, created, _ = upsert_tender(db, portal, t.tender_id, data)
                    if det is not None:
                        apply_details(db, portal, tender, det, nic.tender_url(t.work_item_id))
                    stored += 1
                    if created:
                        log.new += 1
                    else:
                        log.updated += 1
                db.commit()
                offset += PAGE_SIZE
                if len(rows) < PAGE_SIZE or (count is not None and offset >= count):
                    break
            fails = 0
        except GepnicError as exc:
            db.rollback()
            fails += 1
            log.errors += 1
            log(f"'{org}': skipped ({exc})")
            if fails >= ORG_FAILS_TO_STOP:
                raise GepnicError(f"{ORG_FAILS_TO_STOP} organisations failed in a row; stopping this run") from exc
    if len(remembered) > MAX_REMEMBERED:
        remembered = dict(sorted(remembered.items(), key=lambda kv: kv[1])[-MAX_REMEMBERED:])
    portal = db.get(SourcePortal, portal.id)
    portal.config = {**(portal.config or {}), "not_relevant": remembered}
    db.commit()
    log(f"{len(seen)} active tender(s) listed: {stored} relevant saved/updated, {skipped} not relevant, {probes} judged by their description")


def apply_details(db: Session, portal: SourcePortal, t: Tender, d: NicDetails, url: str) -> None:
    if d.org_chain:
        parts = [p.strip() for p in d.org_chain.split("||") if p.strip()]
        buyer = find_or_create_buyer(db, t.org_id, parts[0], None, " / ".join(parts[1:]) or None, d.state or portal.state)
        t.buyer_id = buyer.id
    data: dict[str, Any] = {
        "category": d.category, "tender_type": d.tender_type, "tender_value": d.tender_value, "emd_amount": d.emd_amount,
        "emd_exempt_msme": d.emd_exempt, "doc_fee": d.doc_fee, "bid_open_at": d.bid_open_at, "prebid_at": d.prebid_at,
        "location": (d.location or "")[:300] or None, "state": d.state, "bid_end_at": d.bid_end_at,
    }
    if not t.description and d.description:
        data["description"] = d.description
    upsert_tender(db, portal, t.portal_tender_id, data)
    have = set(db.scalars(select(TenderDocument.name).where(TenderDocument.tender_id == t.id)))
    for doc in d.documents:
        if doc["name"] not in have:
            size = int(float(doc["size_kb"]) * 1024) if doc.get("size_kb") else None
            db.add(TenderDocument(org_id=t.org_id, tender_id=t.id, name=doc["name"], kind=doc["kind"], url=url, size_bytes=size,
                                  text_extracted=False, is_demo=False))
    known = set(db.scalars(select(Corrigendum.title).where(Corrigendum.tender_id == t.id)))
    for c in d.corrigenda:
        title = f"Corrigendum on the portal: {c['title']}"[:500]
        if title not in known:
            db.add(Corrigendum(org_id=t.org_id, tender_id=t.id, published_at=c["published_at"] or datetime.now(IST), title=title,
                               changes=[{"field": c.get("type") or "Corrigendum", "old": "—", "new": c["title"][:200]}], is_demo=False))
    ef = db.scalar(select(ExtractedFields).where(ExtractedFields.tender_id == t.id))
    if ef is None:
        ef = ExtractedFields(org_id=t.org_id, tender_id=t.id, is_demo=False)
        db.add(ef)
    if ef.verified_at is None:  # never overwrite what a user verified
        ef.emd, ef.tender_value, ef.bid_validity_days = d.emd_amount, d.tender_value, d.bid_validity_days
        ef.msme_exemption = d.emd_exempt or None
        ef.key_dates = {k: v.isoformat() for k, v in (("published_at", d.published_at), ("bid_end_at", d.bid_end_at),
                                                      ("bid_open_at", d.bid_open_at), ("prebid_at", d.prebid_at)) if v}
        bits = [b for b in (d.pre_qualification and f"Pre-qualification: {d.pre_qualification}",
                            d.period_of_work_days and f"Period of work: {d.period_of_work_days} days",
                            d.product_category and f"Product category: {d.product_category}") if b]
        ef.eligibility_summary = "; ".join(bits) or None
        ef.confidence = 0.9
        ef.model = MODEL
    ef.updated_at = datetime.now(IST)
    db.flush()


def fetch_details(db: Session, portal: SourcePortal, nic: GepnicClient, log: RunLog) -> None:
    """Details for relevant open tenders not read yet, plus a 12-hourly re-read of tracked ones (corrigenda)."""
    now = datetime.now(IST)
    read = select(ExtractedFields.id).where(ExtractedFields.tender_id == Tender.id, ExtractedFields.model == MODEL)
    stale_tracked = select(BidTracking.id).where(BidTracking.tender_id == Tender.id).exists() & select(ExtractedFields.id).where(
        ExtractedFields.tender_id == Tender.id, ExtractedFields.updated_at < now - RECHECK_TRACKED).exists()
    q = (
        select(Tender)
        .where(Tender.portal_id == portal.id, Tender.is_demo.is_(False), Tender.status == "open", or_(~read.exists(), stale_tracked))
        .order_by(Tender.relevance_score.desc(), Tender.bid_end_at)
        .limit(DETAIL_LIMIT)
    )
    done = 0
    for t in db.scalars(q).unique().all():
        wid = (t.source_url or "").split("tnid=")[-1]
        if not wid or wid == t.source_url:
            continue
        try:
            d = parse_details(nic.details(wid), portal.state)
        except GepnicError as exc:
            log.errors += 1
            log(f"{t.ref_no}: details not available ({exc})")
            continue
        apply_details(db, portal, t, d, t.source_url)
        done += 1
        if done % 20 == 0:
            db.commit()
    db.commit()
    if done:
        log(f"Read details (EMD, value, fee, location, documents) for {done} tender(s)")


def run(db: Session, portal_id: uuid.UUID, run_id: uuid.UUID | None = None, client_factory: Any = GepnicClient) -> CrawlRun:
    portal = db.get(SourcePortal, portal_id)
    if portal is None:
        raise ValueError("Unknown portal")
    now = datetime.now(IST)
    cr = db.get(CrawlRun, run_id) if run_id else None
    if cr is None:
        cr = CrawlRun(org_id=portal.org_id, portal_id=portal.id, started_at=now, status="running", is_demo=False)
        db.add(cr)
    if cr.status == "stopped":
        return cr  # stopped while it was still waiting in the queue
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
        with client_factory(portal.base_url) as nic:
            nic.on_request = guard
            crawl_list(db, portal, nic, log)
            closed = close_expired(db, portal)
            if closed:
                log(f"{closed} tender(s) passed their deadline and are now closed")
            fetch_details(db, portal, nic, log)
        log(f"Done: {log.new} new, {log.updated} updated, {guard.count} requests to {portal.name}")
    except (CrawlStopped, BudgetExceeded) as exc:
        db.rollback()
        error = exc
        status = "stopped" if isinstance(exc, CrawlStopped) else "partial"
        log(f"Stopped early: {exc}. Saved so far: {log.new} new, {log.updated} updated")
    except Exception as exc:  # noqa: BLE001 - record the failure on the Sources page
        db.rollback()
        error = exc
        status = "failed" if (log.new + log.updated) == 0 else "partial"
        log(f"Stopped: {exc}")
        log.lines.extend(traceback.format_exc().splitlines()[-6:])
        log.errors += 1
        if isinstance(exc, crawl_guard.CrawlBlocked):
            log(f"{portal.name} refused our requests: backing off for 6 hours (it resumes by itself)")
    return finish_run(db, cr.id, portal_id, status, log, error, guard.count)
