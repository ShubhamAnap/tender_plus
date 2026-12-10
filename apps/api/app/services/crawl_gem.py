"""GeM crawl (Phase 1): keyword search → relevant bids → bid PDF details → published results.

One run = one `crawl_run` row whose log is shown on the Sources page. Only tenders that match the
keyword dictionary (Settings → Keyword dictionary) are stored, so the database holds what matters to us.
"""

from __future__ import annotations

import re
import traceback
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import BidTracking, CrawlRun, ExtractedFields, SourcePortal, Tender, TenderDocument
from app.scrapers.apify import ApifyConfig, build_input, item_to_bid, run_actor
from app.scrapers.gem_client import GemClient, GemError
from app.services import crawl_guard, documents
from app.services.crawl_guard import GUARD_ERRORS, CrawlStopped, BudgetExceeded
from app.scrapers.gem_parse import GemBid, bid_from_doc, has_bid_details, parse_bid_pdf_text, parse_result_html, pdf_text
from app.services import settings_store
from app.services.india import canonical_state
from app.services.ingest import find_or_create_buyer, record_reverse_auction, results_exist, save_scraped_results, upsert_tender
from app.services.relevance import score_text

MAX_PAGES_PER_TERM = 80  # 800 bids per keyword on the first run; later runs stop at already-seen bids
DRY_PAGES = 5  # pages in a row without a relevant bid before moving to the next keyword
DETAIL_LIMIT = 200  # bid PDFs read per run (most relevant first); the rest follow next run
RESULT_LIMIT = 150  # result pages checked per run
RESULT_RECHECK = timedelta(hours=12)
RESULT_WINDOW = timedelta(days=120)  # stop looking for a result this long after the deadline


class RunLog:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.new = self.updated = self.errors = self.ras = 0

    def __call__(self, msg: str) -> None:
        self.lines.append(f"{datetime.now(IST):%H:%M:%S} {msg}")

    @property
    def text(self) -> str:
        return "\n".join(self.lines[-400:])


def search_terms(dictionary: dict[str, Any]) -> list[str]:
    """Product terms + synonyms from the keyword dictionary, as GeM search phrases."""
    seen: dict[str, None] = {}
    for p in dictionary.get("products", []):
        for t in [p.get("term", ""), *p.get("synonyms", [])]:
            # GeM's search rejects hyphenated text ("off-grid" → HTTP 404) but finds "off grid".
            t = re.sub(r"\s+", " ", str(t).replace("-", " ")).strip()
            if len(t) >= 3 and t.lower() not in {k.lower() for k in seen}:
                seen[t] = None
    return list(seen)


# ---------------------------------------------------------------- step 1: bid list


def _tender_data(bid: GemBid, score: int, tags: list[str]) -> dict[str, Any]:
    now = datetime.now(IST)
    status = "cancelled" if bid.cancelled else ("open" if bid.bid_end_at and bid.bid_end_at > now else "closed")
    return {
        "ref_no": bid.bid_number, "title": bid.title[:2000], "description": bid.description, "category": bid.category,
        "tender_type": bid.tender_type, "published_at": bid.bid_start_at, "bid_start_at": bid.bid_start_at, "bid_end_at": bid.bid_end_at,
        "status": status, "source_url": bid.doc_url, "relevance_score": score, "product_tags": tags[:10],
        "state": canonical_state(bid.ministry),
    }


def crawl_bid_list(db: Session, portal: SourcePortal, gem: GemClient, log: RunLog, since: datetime | None) -> None:
    dictionary = settings_store.get_raw(db, portal.org_id, "keywords")
    terms = search_terms(dictionary)
    log(f"Searching GeM for {len(terms)} keyword(s) from the keyword dictionary" + (f"; new bids since {since:%d %b %H:%M}" if since else " (first run: all open bids)"))
    seen: set[str] = set()
    failed_in_a_row = 0
    for term in terms:
        stored = skipped = 0
        page, total, dry_pages = 1, None, 0
        try:
            while page <= MAX_PAGES_PER_TERM:
                res = gem.search(term, "ongoing_bids", page)
                total = res["total"] if total is None else total
                reached_old = False
                useful = 0
                for doc in res["docs"]:
                    try:
                        bid = bid_from_doc(doc)
                    except Exception:  # noqa: BLE001 - one odd row must not stop the run
                        log.errors += 1
                        continue
                    if since and bid.bid_start_at and bid.bid_start_at < since:
                        reached_old = True
                    if bid.b_id in seen:
                        continue
                    seen.add(bid.b_id)
                    if bid.kind != "bid":
                        # A reverse auction belongs to its parent bid: note it there (direct RAs have no parent).
                        if bid.kind == "ra" and bid.parent_bid_number:
                            parent = record_reverse_auction(db, portal, bid.parent_bid_number, bid.bid_number, bid.b_id, bid.bid_start_at, bid.bid_end_at)
                            if parent is not None:
                                log.ras += 1
                        continue
                    score, tags = score_text(bid.title, bid.description, dictionary)
                    exists = db.scalar(select(Tender.id).where(Tender.portal_id == portal.id, Tender.portal_tender_id == bid.b_id))
                    if score <= 0 and exists is None:
                        skipped += 1
                        continue
                    buyer = find_or_create_buyer(db, portal.org_id, bid.department or bid.ministry or "GeM buyer", bid.ministry, bid.department, canonical_state(bid.ministry))
                    data = _tender_data(bid, score, tags)
                    data["buyer_id"] = buyer.id
                    _, created, _ = upsert_tender(db, portal, bid.b_id, data)
                    stored += 1
                    useful += 1
                    if created:
                        log.new += 1
                    else:
                        log.updated += 1
                db.commit()
                # GeM's "contains" search matches ANY word of a phrase, so long phrases return thousands of
                # unrelated bids: stop a keyword after DRY_PAGES pages in a row that added nothing relevant.
                dry_pages = 0 if useful else dry_pages + 1
                if reached_old or not res["docs"] or page * 10 >= (total or 0) or dry_pages >= DRY_PAGES:
                    break
                page += 1
            failed_in_a_row = 0
            log(f"'{term}': {total or 0} open on GeM, {stored} relevant saved/updated, {skipped} not relevant skipped")
        except GemError as exc:
            db.rollback()
            failed_in_a_row += 1
            log.errors += 1
            log(f"'{term}': skipped ({exc})")
            if failed_in_a_row >= 3:
                raise GemError("GeM failed 3 keywords in a row; stopping this run") from exc


# ---------------------------------------------------------------- step 2: bid documents


def _needs_details(portal: SourcePortal) -> Any:
    has_doc = select(TenderDocument.id).where(TenderDocument.tender_id == Tender.id, TenderDocument.kind == "bid_doc").exists()
    return (
        select(Tender)
        .where(Tender.portal_id == portal.id, Tender.is_demo.is_(False), Tender.status == "open", ~has_doc)
        .order_by(Tender.relevance_score.desc(), Tender.bid_end_at)
        .limit(DETAIL_LIMIT)
    )


def fetch_details(db: Session, portal: SourcePortal, gem: GemClient, log: RunLog) -> None:
    tenders = db.scalars(_needs_details(portal)).unique().all()
    if not tenders:
        return
    done = 0
    for t in tenders:
        try:
            status, ctype, body = gem.get(t.source_url)
            if status != 200 or "pdf" not in ctype:
                log(f"{t.ref_no}: bid document not available (HTTP {status})")
                log.errors += 1
                continue
            text, pages = pdf_text(body)
            doc = apply_details(db, portal, t, parse_bid_pdf_text(text), text, pages, len(body))
            try:  # keep the PDF and its page text (Phase 3); a storage/OCR problem must not lose the parsed fields
                with db.begin_nested():
                    documents.save_and_extract(db, doc, body)
            except Exception as exc:  # noqa: BLE001
                doc.text_status, doc.text_error = "failed", f"Could not keep the file ({exc.__class__.__name__})"
            done += 1
        except (GemError, *GUARD_ERRORS):
            raise
        except Exception as exc:  # noqa: BLE001 - a broken PDF must not stop the run
            log(f"{t.ref_no}: could not read the bid document ({exc.__class__.__name__})")
            log.errors += 1
        if done % 20 == 0:
            db.commit()
    db.commit()
    log(f"Read {done} bid document(s) for EMD, value, state and eligibility")


def apply_details(db: Session, portal: SourcePortal, t: Tender, d: dict[str, Any], text: str, pages: int, size: int) -> TenderDocument:
    buyer_name = d.get("organisation") or (t.buyer.name if t.buyer else None)
    if buyer_name:
        buyer = find_or_create_buyer(db, t.org_id, buyer_name, d.get("ministry"), d.get("department"), d.get("state"))
        t.buyer_id = buyer.id
    emd = d.get("emd_amount")
    data = {
        "emd_amount": emd, "tender_value": d.get("tender_value"), "bid_open_at": d.get("bid_open_at"),
        "published_at": t.published_at or d.get("published_at"), "state": d.get("state") or t.state,
        "location": d.get("office"), "startup_exempt": bool(d.get("startup_relaxation")), "surety_bond_allowed": bool(d.get("surety_bond")),
        "emd_exempt_msme": bool(emd and emd > 0 and re.search(r"eligible for exemption from EMD", text, re.IGNORECASE)),
    }
    if d.get("bid_end_at"):
        data["bid_end_at"] = d["bid_end_at"]
    upsert_tender(db, portal, t.portal_tender_id, data)
    doc = TenderDocument(org_id=t.org_id, tender_id=t.id, name=f"GeM bid document {t.ref_no}.pdf", kind="bid_doc", url=t.source_url,
                         pages=pages, size_bytes=size, text_extracted=True, is_demo=False)
    db.add(doc)
    ef = db.scalar(select(ExtractedFields).where(ExtractedFields.tender_id == t.id))
    if ef is None:
        ef = ExtractedFields(org_id=t.org_id, tender_id=t.id, is_demo=False)
        db.add(ef)
    if ef.verified_at is None:  # never overwrite what a user verified
        ef.emd, ef.tender_value, ef.turnover_req = emd, d.get("tender_value"), d.get("turnover_req")
        ef.experience_req = f"{d['experience_years']} year(s) of past experience with similar supplies" if d.get("experience_years") else None
        ef.msme_exemption = d.get("mse_relaxation")
        ef.make_in_india_clause = d.get("mii_preference")
        ef.bid_validity_days = d.get("bid_validity_days")
        ef.key_dates = {k: d[k].isoformat() for k in ("published_at", "bid_end_at", "bid_open_at") if d.get(k)}
        parts = []
        if d.get("turnover_req"):
            parts.append(f"Bidder turnover ₹{d['turnover_req']:,.0f} (avg. last 3 years)")
        if d.get("oem_turnover_req"):
            parts.append(f"OEM turnover ₹{d['oem_turnover_req']:,.0f}")
        if d.get("experience_years"):
            parts.append(f"{d['experience_years']} year(s) experience")
        if d.get("type_of_bid"):
            parts.append(d["type_of_bid"])
        if d.get("mse_relaxation") is not None:
            parts.append("MSE relaxation: " + ("yes" if d["mse_relaxation"] else "no"))
        if d.get("startup_relaxation") is not None:
            parts.append("Startup relaxation: " + ("yes" if d["startup_relaxation"] else "no"))
        ef.eligibility_summary = "; ".join(parts) or None
        ef.page_refs = {}
        ef.confidence = 0.95
        ef.model = "gem-bid-document"
    return doc


# ---------------------------------------------------------------- step 3: results


def fetch_results(db: Session, portal: SourcePortal, gem: GemClient, log: RunLog) -> None:
    now = datetime.now(IST)
    tracked = select(BidTracking.id).where(BidTracking.tender_id == Tender.id).exists()
    q = (
        select(Tender)
        .where(
            Tender.portal_id == portal.id, Tender.is_demo.is_(False), Tender.status.in_(["open", "closed"]),
            Tender.bid_end_at < now, Tender.bid_end_at > now - RESULT_WINDOW,
            or_(Tender.result_checked_at.is_(None), Tender.result_checked_at < now - RESULT_RECHECK),
        )
        .order_by(tracked.desc(), Tender.relevance_score.desc(), Tender.bid_end_at.desc())
        .limit(RESULT_LIMIT)
    )
    found = checked = 0
    for t in db.scalars(q).unique().all():
        if results_exist(db, t.id):
            continue
        url = f"https://bidplus.gem.gov.in/bidding/bid/getBidResultView/{t.portal_tender_id}"
        try:
            status, ctype, body = gem.get(url)
            if status == 200 and not has_bid_details(body.decode("utf-8", errors="replace")):
                # single-packet bids publish their result on a different page (the two-packet one is empty)
                url = f"https://bidplus.gem.gov.in/bidding/bid/getSinglePacketResultView/{t.portal_tender_id}"
                status, ctype, body = gem.get(url)
        except (GemError, *GUARD_ERRORS):
            raise
        except Exception:  # noqa: BLE001
            log.errors += 1
            continue
        checked += 1
        t.result_checked_at = now
        if t.status == "open":
            t.status = "closed"
        if status != 200 or "html" not in ctype:
            continue
        res = parse_result_html(body.decode("utf-8", errors="replace"))
        if res.bid_number and t.ref_no and res.bid_number != t.ref_no:
            log(f"{t.ref_no}: result page shows {res.bid_number}, skipped")
            continue
        if res.has_financial and any(r.rank for r in res.rows):
            rows = [{"bidder_name": r.bidder_name, "rank": r.rank, "quoted_price": r.quoted_price, "technical_status": r.technical_status,
                     "is_winner": r.is_winner} for r in res.rows]
            save_scraped_results(db, t, rows, url)
            found += 1
        db.commit()
    db.commit()
    if checked:
        log(f"Checked {checked} closed bid(s) for results: {found} result(s) published and saved")


def fetch_ra_results(db: Session, portal: SourcePortal, gem: GemClient, log: RunLog) -> None:
    """After a reverse auction ends, its own result page (RA DETAILS) holds the final prices: they replace
    the bid's result rows, and result alerts go out again only if the winner changed."""
    now = datetime.now(IST)
    q = (
        select(Tender)
        .where(
            Tender.portal_id == portal.id, Tender.is_demo.is_(False), Tender.ra_portal_id.is_not(None), Tender.ra_result_at.is_(None),
            Tender.ra_end_at < now, Tender.ra_end_at > now - RESULT_WINDOW, Tender.status != "cancelled",
            or_(Tender.result_checked_at.is_(None), Tender.result_checked_at < now - RESULT_RECHECK),
        )
        .order_by(Tender.ra_end_at.desc())
        .limit(RESULT_LIMIT)
    )
    found = checked = 0
    for t in db.scalars(q).unique().all():
        url = f"https://bidplus.gem.gov.in/bidding/bid/getBidResultView/{t.ra_portal_id}"
        try:
            status, ctype, body = gem.get(url)
        except (GemError, *GUARD_ERRORS):
            raise
        except Exception:  # noqa: BLE001
            log.errors += 1
            continue
        checked += 1
        t.result_checked_at = now
        if status != 200 or "html" not in ctype:
            continue
        res = parse_result_html(body.decode("utf-8", errors="replace"))
        if res.bid_number and t.ra_number and res.bid_number != t.ra_number:
            log(f"{t.ra_number}: RA result page shows {res.bid_number}, skipped")
            continue
        if res.has_financial and any(r.rank for r in res.rows):
            rows = [{"bidder_name": r.bidder_name, "rank": r.rank, "quoted_price": r.quoted_price, "technical_status": r.technical_status,
                     "is_winner": r.is_winner} for r in res.rows]
            save_scraped_results(db, t, rows, url)
            t.ra_result_at = now
            found += 1
        db.commit()
    db.commit()
    if checked:
        log(f"Checked {checked} finished reverse auction(s): {found} final RA result(s) saved")


def close_expired(db: Session, portal: SourcePortal) -> int:
    now = datetime.now(IST)
    rows = db.scalars(select(Tender).where(Tender.portal_id == portal.id, Tender.status == "open", Tender.bid_end_at < now)).unique().all()
    for t in rows:
        t.status = "closed"
    db.commit()
    return len(rows)


# ---------------------------------------------------------------- Apify fallback


def apify_config(db: Session, org_id: uuid.UUID) -> ApifyConfig:
    integ = settings_store.get_raw(db, org_id, "integrations")
    try:
        max_items = max(1, min(int(integ.get("apify_max_items") or 200), 5000))
    except (TypeError, ValueError):
        max_items = 200
    return ApifyConfig(
        token=settings_store.get_secret(db, org_id, "integrations", "apify_token") or "",
        actor=str(integ.get("apify_gem_actor") or ""), mode=str(integ.get("apify_gem_mode") or "off"),
        max_items=max_items, input_template=str(integ.get("apify_gem_input") or ""),
    )


def ingest_apify(db: Session, portal: SourcePortal, cfg: ApifyConfig, log: RunLog) -> None:
    """Fetch bids through the configured Apify actor and store the relevant ones (same rules as our own crawl)."""
    dictionary = settings_store.get_raw(db, portal.org_id, "keywords")
    terms = search_terms(dictionary)
    log(f"Apify: running actor {cfg.actor} for {len(terms)} keyword(s), at most {cfg.max_items} items")
    items = run_actor(cfg, build_input(cfg, terms))
    stored = skipped = unreadable = 0
    for item in items:
        bid = item_to_bid(item)
        if bid is None:
            unreadable += 1
            continue
        if bid.kind != "bid":
            if bid.kind == "ra" and bid.parent_bid_number and record_reverse_auction(
                db, portal, bid.parent_bid_number, bid.bid_number, bid.b_id, bid.bid_start_at, bid.bid_end_at
            ) is not None:
                log.ras += 1
            continue
        score, tags = score_text(bid.title, bid.description, dictionary)
        existing = db.scalar(
            select(Tender).where(Tender.portal_id == portal.id, or_(Tender.portal_tender_id == bid.b_id, Tender.ref_no == bid.bid_number))
        )
        if score <= 0 and existing is None:
            skipped += 1
            continue
        buyer = find_or_create_buyer(db, portal.org_id, bid.department or bid.ministry or "GeM buyer", bid.ministry, bid.department, canonical_state(bid.ministry))
        data = _tender_data(bid, score, tags)
        data["buyer_id"] = buyer.id
        if not bid.b_id.isdigit():  # no GeM id from the actor: keep any link it gave, else the public bid list
            data["source_url"] = str(item.get("url") or "https://bidplus.gem.gov.in/all-bids")
        _, created, _ = upsert_tender(db, portal, existing.portal_tender_id if existing else bid.b_id, data)
        stored += 1
        if created:
            log.new += 1
        else:
            log.updated += 1
    db.commit()
    log(f"Apify: {len(items)} item(s) returned, {stored} relevant saved/updated, {skipped} not relevant, {unreadable} unreadable")


# ---------------------------------------------------------------- run


def run(db: Session, portal_id: uuid.UUID, run_id: uuid.UUID | None = None, steps: tuple[str, ...] = ("bids", "details", "results")) -> CrawlRun:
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
    blocked_reason = crawl_guard.why_not_run(db, portal)
    if blocked_reason:
        return _skip(db, cr, blocked_reason)
    cr.started_at, cr.status = now, "running"
    db.commit()
    log = RunLog()
    guard = crawl_guard.Guard(db, portal, cr.id)
    error: BaseException | None = None
    last_ok = db.scalar(
        select(CrawlRun.started_at).where(CrawlRun.portal_id == portal.id, CrawlRun.status.in_(["success", "partial"]), CrawlRun.id != cr.id)
        .order_by(CrawlRun.started_at.desc()).limit(1)
    )
    since = last_ok - timedelta(days=1) if last_ok else None
    status = "success"
    apify = apify_config(db, portal.org_id)
    try:
        if apify.enabled and apify.mode == "only":
            if "bids" in steps:
                ingest_apify(db, portal, apify, log)
            closed = close_expired(db, portal)
            log(f"Done (Apify only): {log.new} new, {log.updated} updated, {closed} closed")
        else:
            with GemClient() as gem:
                gem.on_request = guard
                if "bids" in steps:
                    crawl_bid_list(db, portal, gem, log, since)
                closed = close_expired(db, portal)
                if closed:
                    log(f"{closed} tender(s) passed their deadline and are now closed")
                if "details" in steps:
                    fetch_details(db, portal, gem, log)
                if "results" in steps:
                    fetch_ra_results(db, portal, gem, log)
                    fetch_results(db, portal, gem, log)
                log(f"Done: {log.new} new, {log.updated} updated, {log.ras} reverse auction(s) noted, {gem.requests} requests to GeM")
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
            log("GeM refused our requests: backing off for 6 hours (it resumes by itself)")
        if apify.enabled and apify.mode == "fallback" and "bids" in steps and status == "failed":
            try:
                log("Our own GeM fetch failed: trying the Apify fallback")
                ingest_apify(db, portal, apify, log)
                status = "partial" if (log.new + log.updated) else "failed"
            except Exception as aexc:  # noqa: BLE001 - includes ApifyError
                db.rollback()
                log.errors += 1
                log(f"Apify fallback failed too: {aexc}")
    return finish_run(db, cr.id, portal_id, status, log, error, guard.count)


def finish_run(db: Session, run_id: uuid.UUID, portal_id: uuid.UUID, status: str, log: RunLog, error: BaseException | None,
               requests: int) -> CrawlRun:
    """Record the run, count requests against today's cap, back off if blocked, alert admins if the portal is down."""
    cr = db.get(CrawlRun, run_id)
    portal = db.get(SourcePortal, portal_id)
    cr.finished_at = datetime.now(IST)
    cr.status, cr.items_new, cr.items_updated, cr.errors, cr.log = status, log.new, log.updated, log.errors, log.text
    portal.last_run_at, portal.last_status, portal.last_count = cr.finished_at, status, log.new + log.updated
    health = _health(db, portal, status) if status != "stopped" else portal.health
    portal.health = crawl_guard.finish(db, portal, status, error, requests, health)
    db.commit()
    return cr


def _skip(db: Session, cr: CrawlRun, reason: str) -> CrawlRun:
    now = datetime.now(IST)
    cr.status, cr.finished_at = "skipped", now
    cr.log = "\n".join(x for x in ((cr.log or "").strip(), f"{now:%H:%M:%S} Not run: {reason}") if x)
    db.commit()
    return cr


def _health(db: Session, portal: SourcePortal, status: str) -> str:
    """ok after a good run; warning after one failure; down after two in a row (plan §7.10)."""
    if status == "success":
        return "ok"
    prev = db.scalars(select(CrawlRun.status).where(CrawlRun.portal_id == portal.id).order_by(CrawlRun.started_at.desc()).limit(2)).all()
    return "down" if len(prev) >= 2 and all(s == "failed" for s in prev) else "warning"
