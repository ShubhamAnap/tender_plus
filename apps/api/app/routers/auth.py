from __future__ import annotations

import uuid
from datetime import datetime

import jwt
from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select

from app.core.config import IST, get_settings
from app.core.deps import DB, CurrentUser, audit
from app.core.errors import ApiError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import User
from app.schemas.auth import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    MeUpdate,
    RefreshIn,
    ResetPasswordIn,
    TokenOut,
    UserOut,
)
from app.schemas.common import OkOut
from app.services.email import render, send_email

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "tp_refresh"


def _set_refresh(response: Response, user: User, remember: bool) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        create_refresh_token(user.id, user.token_version),
        max_age=s.refresh_token_days * 86400 if remember else None,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def _is_mobile(request: Request) -> bool:
    return request.headers.get("x-client", "").lower() == "mobile"


def _token_out(user: User, request: Request) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(user.id, user.role),
        expires_in=get_settings().access_token_minutes * 60,
        user=UserOut.model_validate(user),
        refresh_token=create_refresh_token(user.id, user.token_version) if _is_mobile(request) else None,
    )


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, response: Response, request: Request, db: DB) -> TokenOut:
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        audit(db, None, "auth.login_failed", "user", None, {"email": body.email}, request)
        db.commit()
        raise ApiError(401, "Incorrect e-mail or password", "invalid_credentials")
    if not user.is_active:
        raise ApiError(403, "This account is deactivated", "inactive")
    user.last_login_at = datetime.now(IST)
    audit(db, user, "auth.login", "user", user.id, {"remember_me": body.remember_me}, request)
    db.commit()
    if not _is_mobile(request):
        _set_refresh(response, user, body.remember_me)
    return _token_out(user, request)


@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: DB, body: RefreshIn | None = None) -> TokenOut:
    token = request.cookies.get(REFRESH_COOKIE) or (body.refresh_token if body else None)
    if not token:
        raise ApiError(401, "No session", "unauthorized")
    try:
        payload = decode_token(token, "refresh")
    except jwt.InvalidTokenError as exc:
        raise ApiError(401, "Session expired", "unauthorized") from exc
    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.is_active or payload.get("tv") != user.token_version:
        raise ApiError(401, "Session expired", "unauthorized")
    if not _is_mobile(request):
        _set_refresh(response, user, remember=True)
    return _token_out(user, request)


@router.post("/logout", response_model=OkOut)
def logout(response: Response) -> OkOut:
    response.delete_cookie(REFRESH_COOKIE, path="/")
    return OkOut()


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: MeUpdate, user: CurrentUser, db: DB, request: Request) -> User:
    data = body.model_dump(exclude_unset=True)
    for k in ("notification_prefs", "preferences"):
        if k in data and data[k] is not None:
            data[k] = {**(getattr(user, k) or {}), **data[k]}
    for k, v in data.items():
        setattr(user, k, v)
    audit(db, user, "settings.profile_update", "user", user.id, {"fields": sorted(data)}, request)
    db.commit()
    db.refresh(user)
    return user


@router.post("/change-password", response_model=OkOut)
def change_password(body: ChangePasswordIn, user: CurrentUser, db: DB, request: Request, response: Response) -> OkOut:
    if not verify_password(body.current_password, user.password_hash):
        raise ApiError(400, "Current password is incorrect", "invalid_password")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    audit(db, user, "auth.password_change", "user", user.id, None, request)
    db.commit()
    _set_refresh(response, user, remember=True)
    return OkOut(message="Password changed. Other sessions were signed out.")


@router.post("/forgot-password", response_model=OkOut)
def forgot_password(body: ForgotPasswordIn, db: DB) -> OkOut:
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user and user.is_active:
        token = create_reset_token(user.id, user.token_version)
        link = f"{get_settings().app_url}/reset-password?token={token}"
        try:
            send_email(
                [user.email],
                "Reset your TenderPulse password",
                render("password_reset.html", subject="Reset password", heading="Password reset", demo=False, name=user.name, link=link),
            )
        except OSError:
            pass  # do not reveal mail problems or whether the account exists
    return OkOut(message="If that e-mail exists, a reset link has been sent.")


@router.post("/reset-password", response_model=OkOut)
def reset_password(body: ResetPasswordIn, db: DB) -> OkOut:
    try:
        payload = decode_token(body.token, "reset")
    except jwt.InvalidTokenError as exc:
        raise ApiError(400, "This reset link is invalid or has expired", "invalid_token") from exc
    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None or payload.get("tv") != user.token_version:
        raise ApiError(400, "This reset link was already used", "invalid_token")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    audit(db, user, "auth.password_reset", "user", user.id)
    db.commit()
    return OkOut(message="Password updated. You can sign in now.")
