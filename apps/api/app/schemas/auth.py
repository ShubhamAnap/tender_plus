from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ORM

Role = Literal["admin", "manager", "analyst", "viewer"]


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    remember_me: bool = True


class UserOut(ORM):
    id: uuid.UUID
    name: str
    email: str
    role: str
    phone: str | None = None
    timezone: str
    theme: str
    avatar_url: str | None = None
    is_active: bool
    notification_prefs: dict[str, Any]
    preferences: dict[str, Any]
    last_login_at: datetime | None = None
    created_at: datetime
    is_demo: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    # Only for native/mobile clients (request header "X-Client: mobile"); browsers use the httpOnly cookie.
    refresh_token: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class MeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    timezone: str | None = None
    theme: Literal["light", "dark", "system"] | None = None
    avatar_url: str | None = None
    notification_prefs: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=200)


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    role: Role = "analyst"
    phone: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


class UserUpdate(BaseModel):
    name: str | None = None
    role: Role | None = None
    phone: str | None = None
    is_active: bool | None = None
