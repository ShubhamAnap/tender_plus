from __future__ import annotations

import uuid
from typing import Annotated, Any
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.deps import DB, Admin, CurrentUser, audit
from app.core.errors import ApiError, forbidden, not_found
from app.core.security import create_oauth_state, decode_token
from app.models import AuditLog, User
from app.schemas.common import OkOut, Page
from app.schemas.misc import GoogleConnectOut, SettingOut, SmtpTestIn
from app.schemas.tenders import AuditOut
from app.services import gmail
from app.services import settings_store as store
from app.services.email import mail_config, render, send_email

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
    value = store.get_public(db, user.org_id, key)
    if key == "integrations":
        value.update(_mail_status(value))
        value.update(_ai_status(db, user.org_id))
    return SettingOut(key=key, value=value)


def _ai_status(db: Any, org_id: Any) -> dict[str, Any]:
    """Read-only: AI spend this month (shown next to the budget)."""
    from app.services import ai_extract

    spent, calls = ai_extract.spent_this_month(db, org_id)
    return {"ai_spent_month_inr": round(spent, 2), "ai_calls_month": calls}


def _mail_status(value: dict[str, Any]) -> dict[str, Any]:
    """Read-only facts for the E-mail card: where mail goes now and the redirect URI to register at Google."""
    cfg = mail_config()
    if cfg["via"] == "gmail":
        via = "gmail_app" if value.get("google_refresh_token_set") else "gmail_server"
    else:
        via = "smtp_app" if value.get("smtp_host") else "smtp_server"
    return {
        "mail_via": via,
        "mail_from_effective": cfg["from"],
        "google_connected": bool(value.get("google_refresh_token_set")),
        "google_redirect_uri": gmail.redirect_uri(get_settings().app_url),
    }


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
    if key == "integrations":
        body = {k: v for k, v in body.items() if k not in ("google_refresh_token", "google_email", "ai_spent_month_inr", "ai_calls_month")}
    value = store.update(db, user.org_id, key, body)
    if key == "integrations":
        value.update(_mail_status(value))
        value.update(_ai_status(db, user.org_id))
    safe = sorted(body) if key == "integrations" else body
    audit(db, user, "settings.update", "setting", key, {"fields": safe} if key == "integrations" else {"changed": sorted(body)}, request)
    db.commit()
    return SettingOut(key=key, value=value)


@router.post("/settings/integrations/test-smtp", response_model=OkOut)
def test_smtp(body: SmtpTestIn, user: Admin) -> OkOut:
    """Send a test e-mail through whichever route is active (saved SMTP, connected Gmail, or server settings)."""
    try:
        send_email([body.to], "TenderPulse e-mail test", render("simple.html", subject="E-mail test", heading="E-mail test", demo=False,
                                                             body="If you can read this, TenderPulse can send e-mail."))
    except OSError as exc:
        raise ApiError(502, f"E-mail error: {exc}", "smtp_error") from exc
    via = mail_config()
    return OkOut(message=f"Test e-mail sent to {body.to} via {'Gmail' if via['via'] == 'gmail' else 'SMTP'}")


@router.post("/settings/integrations/google/connect", response_model=GoogleConnectOut)
def google_connect(user: Admin, db: DB) -> GoogleConnectOut:
    """Start "Connect Gmail": returns the Google sign-in URL. Client ID and secret must be saved first."""
    client_id = store.get_raw(db, user.org_id, "integrations").get("google_client_id")
    if not client_id or not store.get_secret(db, user.org_id, "integrations", "google_client_secret"):
        raise ApiError(422, "Save the Google client ID and client secret first", "validation_error")
    url = gmail.auth_url(str(client_id), gmail.redirect_uri(get_settings().app_url), create_oauth_state(user.id))
    return GoogleConnectOut(url=url)


def _back_to_settings(**params: str) -> RedirectResponse:
    query = urlencode({"section": "integrations", **params})
    return RedirectResponse(f"{get_settings().app_url.rstrip('/')}/settings?{query}", status_code=303)


@router.get("/settings/integrations/google/callback", include_in_schema=False)
def google_callback(db: DB, request: Request, state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    """Google redirects the browser here after sign-in. Authenticated by the signed `state`, not a session."""
    try:
        user_id = uuid.UUID(decode_token(state, "oauth_state")["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return _back_to_settings(gmail="error", reason="The sign-in link expired. Click Connect Gmail again.")
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.role != "admin":
        return _back_to_settings(gmail="error", reason="Only an admin can connect Gmail.")
    if error or not code:
        reason = "Google sign-in was cancelled." if error == "access_denied" else f"Google sign-in failed ({error or 'no code'})."
        return _back_to_settings(gmail="error", reason=reason)
    client_id = str(store.get_raw(db, user.org_id, "integrations").get("google_client_id") or "")
    client_secret = store.get_secret(db, user.org_id, "integrations", "google_client_secret") or ""
    try:
        refresh, email = gmail.exchange_code(client_id, client_secret, code, gmail.redirect_uri(get_settings().app_url))
    except gmail.MailError as exc:
        return _back_to_settings(gmail="error", reason=f"Google refused the connection: {exc}")
    store.update(db, user.org_id, "integrations", {"google_refresh_token": refresh, "google_email": email or ""})
    audit(db, user, "settings.gmail_connected", "setting", "integrations", {"account": email}, request)
    db.commit()
    return _back_to_settings(gmail="connected")


@router.post("/settings/integrations/google/disconnect", response_model=OkOut)
def google_disconnect(user: Admin, db: DB, request: Request) -> OkOut:
    token = store.get_secret(db, user.org_id, "integrations", "google_refresh_token")
    if token:
        gmail.revoke(token)
    store.update(db, user.org_id, "integrations", {"google_refresh_token": "", "google_email": ""})
    audit(db, user, "settings.gmail_disconnected", "setting", "integrations", {}, request)
    db.commit()
    return OkOut(message="Gmail disconnected")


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


