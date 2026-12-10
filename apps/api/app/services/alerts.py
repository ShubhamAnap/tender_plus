"""Alert engine (section 7.5): matching, previews, test sends, instant + digest dispatch."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import AlertLog, Corrigendum, KeywordProfile, Notification, Tender, TenderDocument, User
from app.schemas.tenders import TenderFilters, TenderListItem
from app.services.email import render, send_email
from app.services.filters import profile_to_filters, search_tenders
from app.services.relevance import matched_keywords

MAX_DIGEST_ITEMS = 30
DEFAULT_SEND_TIMES = ["09:00", "17:00"]
SLOT_MINUTES = 15  # Beat runs the digest check every 15 minutes; send times are rounded down to a slot


def preview(db: Session, profile: Any, org_id: uuid.UUID, sample_size: int = 8) -> tuple[int, int, list[TenderListItem]]:
    f = profile_to_filters(profile)
    week = profile_filters_since(f, days=7)
    _, matches_7d = search_tenders(db, week, org_id, page_size=1)
    open_f = f.model_copy(update={"status": ["open"]})
    sample, matches_open = search_tenders(db, open_f, org_id, sort="relevance", page_size=sample_size)
    return matches_7d, matches_open, sample


def profile_filters_since(f: TenderFilters, days: int) -> TenderFilters:
    since = (datetime.now(IST) - timedelta(days=days)).date()
    return f.model_copy(update={"published_from": since})


def recipients_for(profile: KeywordProfile) -> list[str]:
    rec = [r for r in (profile.recipients or []) if "@" in r]
    if not rec and profile.user:
        rec = [profile.user.email]
    return rec


def _match_map(profile: KeywordProfile, items: list[TenderListItem], db: Session) -> dict[str, list[str]]:
    if not items:
        return {}
    descs = dict(db.execute(select(Tender.id, Tender.description).where(Tender.id.in_([i.id for i in items]))).all())
    return {str(i.id): matched_keywords(list(profile.include_keywords or []), i.title, descs.get(i.id)) for i in items}


def doc_links(db: Session, tender_ids: list[uuid.UUID]) -> dict[str, list[dict[str, str]]]:
    """Per tender: the bid document(s) and every corrigendum (plan §7.12: alert e-mails link the documents)."""
    out: dict[str, list[dict[str, str]]] = {}
    if not tender_ids:
        return out
    docs = db.execute(
        select(TenderDocument.tender_id, TenderDocument.name, TenderDocument.url, TenderDocument.kind)
        .where(TenderDocument.tender_id.in_(tender_ids), TenderDocument.url != "")
        .order_by(TenderDocument.created_at)
    ).all()
    for tid, name, url, kind in docs:
        label = "Bid document" if kind == "bid_doc" else ("Corrigendum" if kind == "corrigendum" else name)
        out.setdefault(str(tid), []).append({"label": label[:80], "url": url})
    corr = db.execute(
        select(Corrigendum.tender_id, Corrigendum.title, Corrigendum.published_at, TenderDocument.url)
        .outerjoin(TenderDocument, TenderDocument.id == Corrigendum.document_id)
        .where(Corrigendum.tender_id.in_(tender_ids))
        .order_by(Corrigendum.published_at)
    ).all()
    for tid, title, when, url in corr:
        if url and any(d["url"] == url for d in out.get(str(tid), [])):
            continue
        out.setdefault(str(tid), []).append(
            {"label": f"Corrigendum {when.astimezone(IST):%d %b}: {title}"[:120], "url": url or f"/tenders/{tid}?tab=corrigenda"}
        )
    return out


def slot_of(now: datetime) -> str:
    n = now.astimezone(IST)
    return f"{n.hour:02d}:{n.minute // SLOT_MINUTES * SLOT_MINUTES:02d}"


def is_due(profile: KeywordProfile, now: datetime) -> bool:
    """Digest profiles send at their own send times (IST); weekly ones on Monday at the first send time."""
    times = sorted(profile.send_times or DEFAULT_SEND_TIMES)
    slot = slot_of(now)
    if profile.frequency == "weekly":
        return now.astimezone(IST).weekday() == 0 and slot == times[0]
    return slot in times


def send_test(db: Session, profile: KeywordProfile, org_id: uuid.UUID) -> tuple[list[str], int]:
    """Send a test e-mail with the current top matches. Raises on SMTP failure (logged)."""
    _, _, sample = preview(db, profile, org_id, sample_size=5)
    to = recipients_for(profile)
    subject = f"[TEST] TenderPulse alert: {profile.name} — {len(sample)} matching tenders"
    html = render(
        "digest.html",
        subject=subject,
        heading="Test alert",
        demo=any(t.is_demo for t in sample),
        intro=f"This is a test of your alert “{profile.name}”. These open tenders match it right now:"
        if sample
        else f"This is a test of your alert “{profile.name}”. No open tenders match it right now.",
        groups=[{"name": profile.name, "total": len(sample), "tenders": sample, "matches": _match_map(profile, sample, db)}] if sample else [],
    )
    log = AlertLog(
        org_id=org_id,
        profile_id=profile.id,
        tender_id=sample[0].id if sample else None,
        channel="email",
        kind="test",
        recipients=to,
        subject=subject,
        sent_at=datetime.now(IST),
        is_demo=profile.is_demo,
    )
    try:
        send_email(to, subject, html)
        log.status = "sent"
    except Exception as exc:  # noqa: BLE001 - surface SMTP problems to the user
        log.status = "failed"
        log.error = str(exc)[:500]
        db.add(log)
        db.flush()
        raise
    db.add(log)
    db.flush()
    return to, len(sample)


def _already_sent(db: Session, profile_id: uuid.UUID, tender_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not tender_ids:
        return set()
    rows = db.scalars(
        select(AlertLog.tender_id).where(
            AlertLog.profile_id == profile_id, AlertLog.tender_id.in_(tender_ids), AlertLog.kind != "test"
        )
    )
    return {r for r in rows if r}


def dispatch_profile(db: Session, profile: KeywordProfile, kind: str, since_days: int = 1) -> int:
    """Find new matches not yet sent for this profile and deliver them. Returns tenders delivered."""
    f = profile_filters_since(profile_to_filters(profile), days=since_days)
    f = f.model_copy(update={"status": ["open"]})
    items, total = search_tenders(db, f, profile.org_id, sort="deadline", page_size=200)
    sent = _already_sent(db, profile.id, [i.id for i in items])
    fresh = [i for i in items if i.id not in sent]
    if not fresh:
        return 0
    now = datetime.now(IST)
    shown = fresh[:MAX_DIGEST_ITEMS]
    matches = _match_map(profile, shown, db)
    docs = doc_links(db, [t.id for t in shown]) if getattr(profile, "attach_documents", True) else {}
    if "email" in (profile.channels or []):
        to = recipients_for(profile)
        if kind == "instant":
            subject = f"New tender: {shown[0].title[:80]}" if len(shown) == 1 else f"{len(fresh)} new tenders for “{profile.name}”"
            html = render("instant_alert.html", subject=subject, heading=profile.name, demo=profile.is_demo, profile_name=profile.name, tenders=shown, matches=matches, docs=docs)
        else:
            subject = f"TenderPulse digest: {len(fresh)} new tenders for “{profile.name}”"
            html = render(
                "digest.html",
                subject=subject,
                heading="Daily digest" if kind == "daily_digest" else "Weekly digest",
                demo=profile.is_demo,
                intro="New tenders since the last digest, sorted by deadline.",
                groups=[{"name": profile.name, "total": len(fresh), "tenders": shown, "matches": matches, "docs": docs}],
            )
        status, error = "sent", None
        try:
            send_email(to, subject, html)
        except Exception as exc:  # noqa: BLE001
            status, error = "failed", str(exc)[:500]
        for t in fresh:
            db.execute(
                pg_insert(AlertLog)
                .values(
                    id=uuid.uuid4(), org_id=profile.org_id, profile_id=profile.id, tender_id=t.id, channel="email",
                    kind="digest" if kind != "instant" else "instant", recipients=to, subject=subject,
                    sent_at=now, status=status, error=error, is_demo=profile.is_demo,
                )
                .on_conflict_do_nothing()
            )
    if "in_app" in (profile.channels or []):
        db.add(
            Notification(
                org_id=profile.org_id,
                user_id=profile.user_id,
                kind="alert",
                title=f"{len(fresh)} new tender{'s' if len(fresh) != 1 else ''} for “{profile.name}”",
                body=shown[0].title,
                link=f"/tenders/{shown[0].id}" if len(shown) == 1 else "/tenders?alert=" + str(profile.id),
                is_demo=profile.is_demo,
            )
        )
    db.flush()
    # WhatsApp last, after e-mail and in-app are already recorded (plan §7.11).
    if "whatsapp" in (profile.channels or []):
        _whatsapp_nonblocking(db, profile, fresh, now)
    return len(fresh)


def _whatsapp_nonblocking(db: Session, profile: KeywordProfile, fresh: list[TenderListItem], now: datetime) -> None:
    """WhatsApp is optional (plan §7.11): no provider configured → log 'skipped'; any error → log 'failed'.
    Never raises, so e-mail / in-app delivery and the rest of the run are never blocked."""
    try:
        from app.services import settings_store

        savepoint = db.begin_nested()  # a DB error here must not poison the caller's transaction
    except Exception:  # noqa: BLE001
        return
    try:
        configured = bool(settings_store.get_raw(db, profile.org_id, "integrations").get("whatsapp_provider"))
        status, error = ("skipped", "WhatsApp provider not configured (optional channel)") if not configured else ("queued", None)
        for t in fresh[:MAX_DIGEST_ITEMS]:
            db.execute(
                pg_insert(AlertLog)
                .values(id=uuid.uuid4(), org_id=profile.org_id, profile_id=profile.id, tender_id=t.id, channel="whatsapp",
                        kind="instant", recipients=[], subject=None, sent_at=now, status=status, error=error, is_demo=profile.is_demo)
                .on_conflict_do_nothing()
            )
        savepoint.commit()
    except Exception:  # noqa: BLE001 - must never block other channels
        savepoint.rollback()


SINCE_DAYS = {"instant": 1, "hourly": 1, "daily_digest": 2, "weekly": 8}


def dispatch_all(db: Session, frequency: str) -> dict[str, int]:
    """Send every active profile of this frequency now (manual trigger / instant + hourly Beat jobs)."""
    out: dict[str, int] = {}
    for p in db.scalars(select(KeywordProfile).where(KeywordProfile.active.is_(True), KeywordProfile.frequency == frequency)):
        out[p.name] = dispatch_profile(db, p, frequency, since_days=SINCE_DAYS.get(frequency, 1))
    db.commit()
    return out


def dispatch_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Beat job every 15 minutes: send daily/weekly digests whose send time falls in this slot.
    A tender already sent to a profile is never sent again, so overlapping windows are harmless."""
    now = now or datetime.now(IST)
    out: dict[str, int] = {}
    q = select(KeywordProfile).where(KeywordProfile.active.is_(True), KeywordProfile.frequency.in_(["daily_digest", "weekly"]))
    for p in db.scalars(q).unique():
        if is_due(p, now):
            out[p.name] = dispatch_profile(db, p, p.frequency, since_days=SINCE_DAYS[p.frequency])
    db.commit()
    return out


def user_email(db: Session, user_id: uuid.UUID) -> str | None:
    u = db.get(User, user_id)
    return u.email if u else None
