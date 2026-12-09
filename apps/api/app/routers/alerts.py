from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select

from app.core.config import IST
from app.core.deps import DB, CurrentUser, Editor, audit
from app.core.errors import ApiError, forbidden, not_found
from app.models import AlertLog, KeywordProfile, Tender, User
from app.schemas.common import OkOut, Page
from app.schemas.misc import AlertLogOut, PreviewOut, ProfileBase, ProfileCreate, ProfileOut, ProfileUpdate, TestSendOut
from app.services import alerts as engine
from app.services.filters import profile_to_filters, search_tenders

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _visible(user: User) -> list:
    """Admins and managers see every profile; others see their own."""
    if user.role in ("admin", "manager"):
        return [KeywordProfile.org_id == user.org_id]
    return [KeywordProfile.org_id == user.org_id, KeywordProfile.user_id == user.id]


def _out(db: DB, p: KeywordProfile) -> ProfileOut:
    f = engine.profile_filters_since(profile_to_filters(p), 7)
    _, n = search_tenders(db, f, p.org_id, page_size=1)
    last = db.scalar(select(func.max(AlertLog.sent_at)).where(AlertLog.profile_id == p.id))
    out = ProfileOut.model_validate(p)
    out.matches_7d = n
    out.last_sent_at = last
    return out


def _get(db: DB, profile_id: uuid.UUID, user: User, write: bool = False) -> KeywordProfile:
    p = db.get(KeywordProfile, profile_id)
    if p is None or p.org_id != user.org_id:
        raise not_found("Alert profile")
    if p.user_id != user.id and user.role not in ("admin", "manager"):
        raise forbidden("This alert belongs to another user") if write else not_found("Alert profile")
    return p


def _clean(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        v = v.strip()
        if v and v.lower() not in {s.lower() for s in seen}:
            seen.append(v)
    return seen


@router.get("/profiles", response_model=list[ProfileOut])
def list_profiles(user: CurrentUser, db: DB) -> list[ProfileOut]:
    rows = db.scalars(select(KeywordProfile).where(*_visible(user)).order_by(KeywordProfile.created_at))
    return [_out(db, p) for p in rows]


@router.post("/profiles", response_model=ProfileOut, status_code=201)
def create_profile(body: ProfileCreate, user: Editor, db: DB, request: Request) -> ProfileOut:
    data = body.model_dump()
    for k in ("include_keywords", "exclude_keywords", "recipients"):
        data[k] = _clean(data[k])
    if not data["include_keywords"]:
        raise ApiError(422, "Add at least one keyword to include", "validation_error")
    p = KeywordProfile(org_id=user.org_id, user_id=user.id, **data)
    db.add(p)
    db.flush()
    audit(db, user, "alerts.create", "keyword_profile", p.id, {"name": p.name}, request)
    db.commit()
    db.refresh(p)
    return _out(db, p)


@router.get("/profiles/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: uuid.UUID, user: CurrentUser, db: DB) -> ProfileOut:
    return _out(db, _get(db, profile_id, user))


@router.patch("/profiles/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: uuid.UUID, body: ProfileUpdate, user: Editor, db: DB, request: Request) -> ProfileOut:
    p = _get(db, profile_id, user, write=True)
    data = body.model_dump(exclude_unset=True)
    for k in ("include_keywords", "exclude_keywords", "recipients"):
        if k in data and data[k] is not None:
            data[k] = _clean(data[k])
    if "include_keywords" in data and not data["include_keywords"]:
        raise ApiError(422, "Add at least one keyword to include", "validation_error")
    for k, v in data.items():
        setattr(p, k, v)
    audit(db, user, "alerts.update", "keyword_profile", p.id, {"fields": sorted(data)}, request)
    db.commit()
    db.refresh(p)
    return _out(db, p)


@router.delete("/profiles/{profile_id}", response_model=OkOut)
def delete_profile(profile_id: uuid.UUID, user: Editor, db: DB, request: Request) -> OkOut:
    p = _get(db, profile_id, user, write=True)
    audit(db, user, "alerts.delete", "keyword_profile", p.id, {"name": p.name}, request)
    db.delete(p)
    db.commit()
    return OkOut(message="Alert deleted")


@router.post("/preview", response_model=PreviewOut)
def preview(body: ProfileBase, user: CurrentUser, db: DB) -> PreviewOut:
    """Live preview for the create/edit form: how many tenders would match."""
    n7, nopen, sample = engine.preview(db, body, user.org_id)
    return PreviewOut(matches_7d=n7, matches_open=nopen, sample=sample)


@router.post("/profiles/{profile_id}/test", response_model=TestSendOut)
def test_profile(profile_id: uuid.UUID, user: Editor, db: DB, request: Request) -> TestSendOut:
    p = _get(db, profile_id, user)
    try:
        to, n = engine.send_test(db, p, user.org_id)
    except OSError as exc:
        db.commit()  # keep the failed log row
        raise ApiError(502, f"Could not send e-mail: {exc}. Is Mailpit/SMTP running?", "smtp_error") from exc
    audit(db, user, "alerts.test", "keyword_profile", p.id, {"to": to}, request)
    db.commit()
    return TestSendOut(ok=True, recipients=to, tenders=n, message=f"Test e-mail sent to {', '.join(to)}")


@router.get("/log", response_model=Page[AlertLogOut])
def alert_log(
    user: CurrentUser,
    db: DB,
    profile_id: uuid.UUID | None = None,
    status: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    conds = [AlertLog.org_id == user.org_id, AlertLog.profile_id.in_(select(KeywordProfile.id).where(*_visible(user)))]
    if profile_id:
        conds.append(AlertLog.profile_id == profile_id)
    if status:
        conds.append(AlertLog.status == status)
    total = db.scalar(select(func.count(AlertLog.id)).where(*conds)) or 0
    rows = db.execute(
        select(AlertLog, Tender.title)
        .outerjoin(Tender, Tender.id == AlertLog.tender_id)
        .where(*conds)
        .order_by(AlertLog.sent_at.desc().nulls_last(), AlertLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        AlertLogOut(
            id=a.id, profile_id=a.profile_id, profile_name=a.profile.name, tender_id=a.tender_id, tender_title=title,
            channel=a.channel, kind=a.kind, recipients=list(a.recipients or []), subject=a.subject, sent_at=a.sent_at,
            status=a.status, error=a.error, opened_at=a.opened_at,
        )
        for a, title in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/dispatch/{frequency}", response_model=dict)
def dispatch_now(frequency: str, user: Editor, db: DB) -> dict:
    """Manually trigger the digest/instant dispatcher (normally run by Celery Beat)."""
    if user.role not in ("admin", "manager"):
        raise forbidden()
    if frequency not in ("instant", "hourly", "daily_digest", "weekly"):
        raise ApiError(400, "Unknown frequency", "bad_request")
    sent = engine.dispatch_all(db, frequency)
    return {"ran_at": datetime.now(IST).isoformat(), "sent": sent}
