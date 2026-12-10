"""Result alerts (plan §7.13 / A10): when a tender's result is saved — scraped, from the results queue or typed in —
tell the people who care: the owner of a tracked tender, the owners of alert profiles the tender matches
(with "result alerts" on), and everyone in the organisation when a watched competitor took part.

One in-app notification + one e-mail per person, listing every reason. E-mail failures never block saving."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BidResult, BidTracking, Bidder, KeywordProfile, Notification, Tender, User
from app.services.filters import profile_to_filters, tender_conditions


def current_winner(db: Session, tender_id: uuid.UUID) -> str | None:
    """Name of the current winner (None if no result yet) — compare before/after a save to avoid repeat alerts."""
    if not _has_results(db, tender_id):
        return None
    name = db.scalar(
        select(Bidder.name).join(BidResult, BidResult.bidder_id == Bidder.id)
        .where(BidResult.tender_id == tender_id, BidResult.is_winner.is_(True)).limit(1)
    )
    return name or ""


def _has_results(db: Session, tender_id: uuid.UUID) -> bool:
    return db.scalar(select(BidResult.id).where(BidResult.tender_id == tender_id).limit(1)) is not None


def result_rows(db: Session, tender_id: uuid.UUID, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.execute(
        select(BidResult, Bidder).join(Bidder, Bidder.id == BidResult.bidder_id)
        .where(BidResult.tender_id == tender_id)
        .order_by(BidResult.rank.asc().nulls_last(), BidResult.quoted_price.asc().nulls_last())
    ).all()
    return [
        {"bidder_name": b.name, "rank": r.rank, "quoted_price": float(r.quoted_price) if r.quoted_price is not None else None,
         "technical_status": r.technical_status, "is_winner": r.is_winner, "watched": b.watched, "is_us": b.is_us}
        for r, b in rows[:limit]
    ]


def profile_matches(db: Session, profile: KeywordProfile, tender: Tender) -> bool:
    """Same matching as the alert itself, minus 'open only' / days-to-deadline (results come after the deadline)."""
    f = profile_to_filters(profile).model_copy(update={"min_days_to_deadline": None, "status": None})
    conds = tender_conditions(f, tender.org_id)
    return db.scalar(select(Tender.id).where(Tender.id == tender.id, *conds)) is not None


def _wants(user: User | None, channel: str) -> bool:
    if user is None or not user.is_active:
        return False
    prefs = user.notification_prefs or {}
    if prefs.get("result_alerts") is False:
        return False
    return prefs.get(channel, True) is not False


def recipients(db: Session, tender: Tender, rows: list[dict[str, Any]]) -> dict[uuid.UUID, list[str]]:
    """user id → reasons."""
    out: dict[uuid.UUID, list[str]] = {}
    tr = db.scalar(select(BidTracking).where(BidTracking.tender_id == tender.id))
    if tr is not None and tr.owner is not None:
        out.setdefault(tr.owner.id, []).append("you track this tender")
    q = select(KeywordProfile).where(
        KeywordProfile.org_id == tender.org_id, KeywordProfile.active.is_(True), KeywordProfile.result_alerts.is_(True)
    )
    for p in db.scalars(q).unique():
        if profile_matches(db, p, tender):
            out.setdefault(p.user_id, []).append(f"it matches your alert “{p.name}”")
    watched = [r["bidder_name"] for r in rows if r.get("watched") and not r.get("is_us")]
    if watched:
        why = "watched competitor " + ", ".join(watched[:3]) + " took part"
        for uid in db.scalars(select(User.id).where(User.org_id == tender.org_id, User.is_active.is_(True))):
            out.setdefault(uid, []).append(why)
    return out


def notify_results(db: Session, tender: Tender, previous_winner: str | None = None) -> int:
    """Call after results are saved and flushed. Sends nothing if the winner did not change. Returns people told."""
    rows = result_rows(db, tender.id)
    if not rows:
        return 0
    winner = next((r for r in rows if r["is_winner"]), None)
    if previous_winner is not None and winner and previous_winner == winner["bidder_name"]:
        return 0
    title = f"Result published: winner {winner['bidder_name']}" if winner else "Result published"
    who = recipients(db, tender, rows)
    if not who:
        return 0
    from app.services.email import render, send_email

    told = 0
    for uid, reasons in who.items():
        user = db.get(User, uid)
        if not _wants(user, "in_app") and not _wants(user, "email"):
            continue
        assert user is not None
        why = "; ".join(dict.fromkeys(reasons))
        if _wants(user, "in_app"):
            db.add(Notification(org_id=tender.org_id, user_id=uid, kind="result", title=title[:300],
                                body=f"{tender.title[:200]} — because {why}", link=f"/tenders/{tender.id}?tab=results", is_demo=tender.is_demo))
        if _wants(user, "email"):
            try:
                send_email([user.email], f"{title[:90]} — {tender.title[:60]}",
                           render("result.html", subject=title, heading=title, demo=tender.is_demo, tender=tender, rows=rows, reasons=why))
            except Exception:  # noqa: BLE001 - mail problems never block saving results
                pass
        told += 1
    db.flush()
    return told

