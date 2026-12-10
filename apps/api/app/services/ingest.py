"""Ingestion pipeline (plan §7.1): portal registry sync, buyer lookup, tender upsert with change detection,
scraped results, and the notifications that follow (corrigendum + result alerts for tracked tenders)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_ORG_ID, IST, REPO_ROOT
from app.models import Bidder, BidResult, BidTracking, Corrigendum, Notification, Organisation, SourcePortal, Tender
from app.services import settings_store
from app.services.normalise import normalise_bidder_name, normalise_org_name

# Fields whose change on the portal is recorded as a corrigendum (plan §7.1).
TRACKED_FIELDS = ("bid_end_at", "bid_open_at", "tender_value", "emd_amount", "status")
FIELD_LABELS = {"bid_end_at": "Bid end date", "bid_open_at": "Bid opening date", "tender_value": "Estimated value", "emd_amount": "EMD", "status": "Status"}


# ---------------------------------------------------------------- portals


def portals_file() -> Any:
    for p in (REPO_ROOT / "scrapers" / "portals.yaml", REPO_ROOT.parent / "scrapers" / "portals.yaml"):
        if p.exists():
            return p
    return None


def ensure_portals(db: Session, org_id: uuid.UUID = DEFAULT_ORG_ID) -> dict[str, SourcePortal]:
    """Make sure every portal in scrapers/portals.yaml has a source_portal row (live DBs are not seeded).
    Existing rows keep their enabled flag and settings; only name/URL/schedule are refreshed."""
    path = portals_file()
    if path is None:
        return {}
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    for p in cfg.get("portals", []):
        db.execute(
            pg_insert(SourcePortal)
            .values(
                id=uuid.uuid4(), org_id=org_id, code=p["code"], name=p["name"], family=p["family"], base_url=p.get("base_url") or "",
                state=p.get("state"), schedule_cron=p.get("schedule"), requires_india_ip=bool(p.get("requires_india_ip")),
                enabled=p["family"] in IMPLEMENTED_FAMILIES, health="ok", config={}, is_demo=False,
            )
            .on_conflict_do_update(  # keep enabled flag + settings; refresh what the registry owns
                index_elements=["code"],
                set_={"name": p["name"], "family": p["family"], "base_url": p.get("base_url") or "", "state": p.get("state"),
                      "requires_india_ip": bool(p.get("requires_india_ip"))},
            )
        )
    db.flush()
    rows = db.scalars(select(SourcePortal)).all()
    return {r.code: r for r in rows}


# Families with a working fetcher. Others stay disabled until their phase lands.
IMPLEMENTED_FAMILIES = {"gem", "gepnic", "html_list"}


# ---------------------------------------------------------------- buyers


def find_or_create_buyer(
    db: Session, org_id: uuid.UUID, name: str, ministry: str | None = None, department: str | None = None, state: str | None = None,
) -> Organisation:
    norm = normalise_org_name(name)[:300]
    org = db.scalar(select(Organisation).where(Organisation.org_id == org_id, Organisation.normalised_name == norm, Organisation.is_demo.is_(False)))
    if org is None:
        low = f"{name} {ministry or ''}".lower()
        kind = "state" if state and (ministry or "").strip().lower() == state.lower() else "central"
        if any(x in low for x in (" limited", " ltd", "corporation", "nigam", "psu")):
            kind = "psu"
        elif any(x in low for x in ("agency", "development authority", "neda", "reda")):
            kind = "agency"
        org = Organisation(org_id=org_id, name=name[:300], normalised_name=norm, ministry=(ministry or None) and ministry[:300],
                           department=(department or None) and department[:300], state=state, type=kind, is_demo=False)
        db.add(org)
        db.flush()
    else:
        org.ministry = org.ministry or ministry
        org.department = org.department or department
        org.state = org.state or state
    return org


# ---------------------------------------------------------------- tenders


def content_hash(data: dict[str, Any]) -> str:
    def enc(v: Any) -> Any:
        if isinstance(v, datetime):
            return v.isoformat()
        if isinstance(v, Decimal):
            return str(v)
        return v

    return hashlib.sha256(json.dumps({k: enc(v) for k, v in sorted(data.items())}, default=str).encode()).hexdigest()


def _fmt(field: str, v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, datetime):
        return v.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")
    if isinstance(v, Decimal):
        return f"₹{v:,.0f}"
    return str(v)


def upsert_tender(db: Session, portal: SourcePortal, portal_tender_id: str, data: dict[str, Any]) -> tuple[Tender, bool, list[dict[str, str]]]:
    """Insert or update one tender. Returns (tender, created, corrigendum changes).
    `data` holds Tender column values; None values never overwrite known values."""
    now = datetime.now(IST)
    t = db.scalar(select(Tender).where(Tender.portal_id == portal.id, Tender.portal_tender_id == portal_tender_id))
    created = t is None
    if data.get("relevance_score") is not None:  # crawls send the keyword score; an AI verdict, once given, is kept
        from app.services.relevance import combined_score

        data = {**data, "keyword_score": data["relevance_score"],
                "relevance_score": combined_score(data["relevance_score"], t.ai_relevant if t else None, t.ai_score if t else None)}
    changes: list[dict[str, str]] = []
    if created:
        t = Tender(org_id=portal.org_id, portal_id=portal.id, portal_tender_id=portal_tender_id, is_demo=False, fetched_at=now)
        for k, v in data.items():
            if v is not None:
                setattr(t, k, v)
        db.add(t)
    else:
        for k, v in data.items():
            if v is None:
                continue
            old = getattr(t, k)
            if old == v:
                continue
            if k == "status" and old in ("awarded", "cancelled", "retendered") and v in ("open", "closed"):
                continue  # a list row never downgrades a known outcome
            if k in TRACKED_FIELDS and old is not None:
                if k == "status" and not (old == "open" and v == "cancelled"):
                    pass  # open→closed/awarded is normal progress, not a corrigendum
                else:
                    changes.append({"field": FIELD_LABELS.get(k, k), "old": _fmt(k, old), "new": _fmt(k, v)})
            setattr(t, k, v)
    t.content_hash = content_hash({k: v for k, v in data.items() if k not in ("relevance_score", "keyword_score")})
    t.last_verified_at = now
    db.flush()
    if changes:
        db.add(Corrigendum(org_id=t.org_id, tender_id=t.id, published_at=now, title="Changed on the portal: " + ", ".join(c["field"] for c in changes),
                           changes=changes, is_demo=False))
        notify_tracked(db, t, "corrigendum", f"Changed: {', '.join(c['field'] for c in changes)}", t.title[:200],
                       email=("corrigendum.html", {"changes": changes}))
        db.flush()
    return t, created, changes


def record_reverse_auction(db: Session, portal: SourcePortal, parent_ref: str, ra_number: str, ra_portal_id: str,
                           ra_start_at: datetime | None, ra_end_at: datetime | None) -> Tender | None:
    """A GeM reverse auction (RA) was announced for a bid we hold: note it on the parent tender, add a
    corrigendum-style entry to its history and tell the tracker owner. Returns the parent, or None if unknown."""
    t = db.scalar(select(Tender).where(Tender.portal_id == portal.id, Tender.ref_no == parent_ref))
    if t is None:
        return None
    new = t.ra_number != ra_number
    changed_end = not new and ra_end_at is not None and t.ra_end_at != ra_end_at
    t.ra_number, t.ra_portal_id = ra_number, ra_portal_id
    if ra_end_at is not None:
        t.ra_end_at = ra_end_at
    if not (new or changed_end):
        return t
    now = datetime.now(IST)
    when = f"{ra_end_at.astimezone(IST):%d %b %Y %H:%M} IST" if ra_end_at else "date not given"
    if new:
        title = f"Reverse auction {ra_number} announced — ends {when}"
        changes = [{"field": "Reverse auction", "old": "—", "new": ra_number}]
        if ra_start_at:
            changes.append({"field": "RA starts", "old": "—", "new": f"{ra_start_at.astimezone(IST):%d %b %Y %H:%M} IST"})
        changes.append({"field": "RA ends", "old": "—", "new": when})
    else:
        title = f"Reverse auction {ra_number} end changed — now {when}"
        changes = [{"field": "RA ends", "old": "earlier date", "new": when}]
    db.add(Corrigendum(org_id=t.org_id, tender_id=t.id, published_at=now, title=title[:500], changes=changes, is_demo=False))
    notify_tracked(db, t, "corrigendum", title, t.title[:200], email=("corrigendum.html", {"changes": changes}))
    db.flush()
    return t


# ---------------------------------------------------------------- results


def save_scraped_results(db: Session, tender: Tender, rows: list[dict[str, Any]], source_url: str) -> int:
    """Store a portal's published result (replacing earlier scraped rows) and alert the tracker owner."""
    from app.routers.results import save_results  # shared with manual entry

    if not rows:
        return 0
    from app.services.result_alerts import current_winner, notify_results

    winner = next((r for r in rows if r.get("is_winner")), None) or next((r for r in rows if r.get("rank") == 1), None)
    before = current_winner(db, tender.id)
    saved = save_results(db, tender, rows, "scraped", winner.get("quoted_price") if winner else None, datetime.now(IST), source_url, replace=True)
    mark_us(db, tender.org_id)
    # tracked owner + matching alert profiles + watched competitors; nothing if the winner is unchanged
    notify_results(db, tender, previous_winner=before)
    return len(saved)


def mark_us(db: Session, org_id: uuid.UUID) -> None:
    """Flag our own company among bidders (name from Settings → Company), so 'our rank' analytics work."""
    company = settings_store.get_raw(db, org_id, "company")
    names = [company.get("company_name") or "", *(company.get("aliases") or [])]
    norms = {normalise_bidder_name(n) for n in names if n}
    norms.discard("")
    if not norms:
        return
    for b in db.scalars(select(Bidder).where(Bidder.org_id == org_id, Bidder.is_us.is_(False), Bidder.normalised_name.in_(norms))):
        b.is_us = True


def results_exist(db: Session, tender_id: uuid.UUID) -> bool:
    return db.scalar(select(BidResult.id).where(BidResult.tender_id == tender_id).limit(1)) is not None


# ---------------------------------------------------------------- notifications


def notify_tracked(db: Session, tender: Tender, kind: str, title: str, body: str, email: tuple[str, dict[str, Any]] | None = None) -> None:
    """In-app + e-mail to the owner of a tracked tender. E-mail failures never block ingestion."""
    tr = db.scalar(select(BidTracking).where(BidTracking.tender_id == tender.id))
    if tr is None or tr.owner is None:
        return
    db.add(Notification(org_id=tender.org_id, user_id=tr.owner.id, kind=kind, title=title[:300], body=body, link=f"/tenders/{tender.id}", is_demo=tender.is_demo))
    if email is None:
        return
    from app.services.email import render, send_email

    template, ctx = email
    try:
        send_email([tr.owner.email], f"{title[:90]} — {tender.title[:60]}", render(template, subject=title, heading=title, demo=tender.is_demo, tender=tender, **ctx))
    except Exception:  # noqa: BLE001 - mail problems are logged by the alert log, never fatal here
        pass
