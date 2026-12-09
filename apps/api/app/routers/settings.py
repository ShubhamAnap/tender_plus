from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select

from app.core.deps import DB, Admin, CurrentUser, audit
from app.core.errors import ApiError, forbidden, not_found
from app.models import AuditLog
from app.schemas.common import OkOut, Page
from app.schemas.misc import SettingOut, SmtpTestIn
from app.schemas.tenders import AuditOut
from app.services import settings_store as store
from app.services.email import render, send_email

router = APIRouter(tags=["settings"])

KEYS = {"company", "keywords", "integrations", "data_export"}
WRITE_ROLE = {"company": ("admin", "manager"), "keywords": ("admin", "manager"), "integrations": ("admin",), "data_export": ("admin", "manager")}
READ_ROLE = {"integrations": ("admin",)}


@router.get("/settings/{key}", response_model=SettingOut)
def get_setting(key: str, user: CurrentUser, db: DB) -> SettingOut:
    if key not in KEYS:
        raise not_found("Setting")
    if key in READ_ROLE and user.role not in READ_ROLE[key]:
        raise forbidden()
    return SettingOut(key=key, value=store.get_public(db, user.org_id, key))


@router.patch("/settings/{key}", response_model=SettingOut)
def patch_setting(key: str, body: dict[str, Any], user: CurrentUser, db: DB, request: Request) -> SettingOut:
    if key not in KEYS:
        raise not_found("Setting")
    if user.role not in WRITE_ROLE[key]:
        raise forbidden()
    if key == "keywords":
        products = body.get("products")
        if products is not None and (not isinstance(products, list) or any(not isinstance(p, dict) or not p.get("term") for p in products)):
            raise ApiError(422, "Each product needs a term", "validation_error")
    value = store.update(db, user.org_id, key, body)
    safe = sorted(body) if key == "integrations" else body
    audit(db, user, "settings.update", "setting", key, {"fields": safe} if key == "integrations" else {"changed": sorted(body)}, request)
    db.commit()
    return SettingOut(key=key, value=value)


@router.post("/settings/integrations/test-smtp", response_model=OkOut)
def test_smtp(body: SmtpTestIn, user: Admin, db: DB) -> OkOut:
    raw = store.get_raw(db, user.org_id, "integrations")
    override = {
        "host": raw.get("smtp_host"), "port": raw.get("smtp_port"), "user": raw.get("smtp_user"),
        "password": store.get_secret(db, user.org_id, "integrations", "smtp_password"), "from": raw.get("mail_from"),
    }
    try:
        send_email([body.to], "TenderPulse e-mail test", render("simple.html", subject="E-mail test", heading="E-mail test", demo=False,
                                                             body="If you can read this, TenderPulse can send e-mail."), override)
    except OSError as exc:
        raise ApiError(502, f"E-mail error: {exc}", "smtp_error") from exc
    return OkOut(message=f"Test e-mail sent to {body.to}")


@router.get("/audit-log", response_model=Page[AuditOut])
def audit_log(
    user: Admin,
    db: DB,
    action: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    conds = [AuditLog.org_id == user.org_id]
    if action:
        conds.append(AuditLog.action.ilike(f"{action}%"))
    total = db.scalar(select(func.count(AuditLog.id)).where(*conds)) or 0
    rows = db.scalars(select(AuditLog).where(*conds).order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": list(rows), "total": total, "page": page, "page_size": page_size}


