from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.core.deps import DB, Admin, audit
from app.core.errors import ApiError, not_found
from app.core.security import hash_password
from app.models import User
from app.schemas.auth import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(admin: Admin, db: DB) -> list[User]:
    return list(db.scalars(select(User).where(User.org_id == admin.org_id).order_by(User.name)))


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, admin: Admin, db: DB, request: Request) -> User:
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise ApiError(409, "A user with this e-mail already exists", "conflict")
    user = User(
        org_id=admin.org_id,
        name=body.name,
        email=body.email.lower(),
        role=body.role,
        phone=body.phone,
        password_hash=hash_password(body.password or secrets.token_urlsafe(16)),
        notification_prefs={},
        preferences={},
    )
    db.add(user)
    db.flush()
    audit(db, admin, "users.invite", "user", user.id, {"email": user.email, "role": user.role}, request)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, admin: Admin, db: DB, request: Request) -> User:
    user = db.get(User, user_id)
    if user is None or user.org_id != admin.org_id:
        raise not_found("User")
    data = body.model_dump(exclude_unset=True)
    if user.id == admin.id and (data.get("role") not in (None, "admin") or data.get("is_active") is False):
        raise ApiError(400, "You cannot demote or deactivate yourself", "bad_request")
    for k, v in data.items():
        setattr(user, k, v)
    if data.get("is_active") is False:
        user.token_version += 1
    audit(db, admin, "users.update", "user", user.id, data, request)
    db.commit()
    db.refresh(user)
    return user
