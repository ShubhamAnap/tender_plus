from __future__ import annotations

import uuid
from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class ErrorOut(BaseModel):
    detail: str
    code: str


class OkOut(BaseModel):
    ok: bool = True
    message: str | None = None


class IdName(ORM):
    id: uuid.UUID
    name: str


class UserMini(ORM):
    id: uuid.UUID
    name: str
    email: str
    role: str
    avatar_url: str | None = None


class Timestamps(ORM):
    created_at: datetime
    updated_at: datetime
