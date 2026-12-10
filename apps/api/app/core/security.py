from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_hasher = PasswordHasher()
ALGO = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _create_token(sub: str, kind: str, expires: timedelta, extra: dict[str, Any] | None = None) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": sub,
        "type": kind,
        "iat": now,
        "exp": now + expires,
        "jti": uuid.uuid4().hex,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, get_settings().jwt_secret, algorithm=ALGO)


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    s = get_settings()
    return _create_token(str(user_id), "access", timedelta(minutes=s.access_token_minutes), {"role": role})


def create_refresh_token(user_id: uuid.UUID, token_version: int) -> str:
    s = get_settings()
    return _create_token(str(user_id), "refresh", timedelta(days=s.refresh_token_days), {"tv": token_version})


def create_reset_token(user_id: uuid.UUID, token_version: int) -> str:
    return _create_token(str(user_id), "reset", timedelta(hours=1), {"tv": token_version})


def create_oauth_state(user_id: uuid.UUID) -> str:
    """Signed, 10-minute state for the Google "Connect Gmail" redirect (CSRF protection)."""
    return _create_token(str(user_id), "oauth_state", timedelta(minutes=10))


def decode_token(token: str, kind: str) -> dict[str, Any]:
    payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGO])
    if payload.get("type") != kind:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def _fernet() -> Fernet:
    key = get_settings().fernet_key
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        # Dev fallback when FERNET_KEY is not a valid key: derive one from JWT_SECRET.
        digest = hashlib.sha256(("fernet:" + get_settings().jwt_secret).encode()).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 6:
        return "••••"
    return value[:3] + "••••" + value[-3:]
