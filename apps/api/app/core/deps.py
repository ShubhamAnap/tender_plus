from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated, Any

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_ORG_ID
from app.core.db import get_db
from app.core.errors import ApiError, forbidden
from app.core.security import decode_token
from app.models import AuditLog, User

ROLES = ("admin", "manager", "analyst", "viewer")
_bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise ApiError(401, "Not authenticated", "unauthorized")
    try:
        payload = decode_token(creds.credentials, "access")
    except jwt.ExpiredSignatureError as exc:
        raise ApiError(401, "Access token expired", "token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ApiError(401, "Invalid token", "unauthorized") from exc
    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise ApiError(401, "User not found or inactive", "unauthorized")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: str) -> Callable[..., User]:
    def _dep(user: CurrentUser) -> User:
        if user.role not in roles:
            raise forbidden(f"Requires role: {', '.join(roles)}")
        return user

    return _dep


# Shorthands: viewers can read everything; analysts and up can change working data.
Editor = Annotated[User, Depends(require_roles("admin", "manager", "analyst"))]
Manager = Annotated[User, Depends(require_roles("admin", "manager"))]
Admin = Annotated[User, Depends(require_roles("admin"))]


def audit(
    db: Session,
    user: User | None,
    action: str,
    entity: str | None = None,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            org_id=user.org_id if user else DEFAULT_ORG_ID,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details or {},
            ip=request.client.host if request and request.client else None,
        )
    )
