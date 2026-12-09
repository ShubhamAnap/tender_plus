from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.core.deps import DB, CurrentUser
from app.services import analytics as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _split(v: list[str] | None) -> list[str]:
    return [x for s in (v or []) for x in s.split(",") if x]


def _kw(frm: date | None, to: date | None, state: list[str] | None, portal: list[str] | None, category: list[str] | None) -> dict[str, Any]:
    return {"frm": frm, "to": to, "state": _split(state), "portal": _split(portal), "category": _split(category)}


@router.get("/overview", response_model=dict)
def overview(user: CurrentUser, db: DB) -> dict[str, Any]:
    """Dashboard payload: KPIs, closing soon, new for you, charts and source health."""
    return svc.overview(db, user.org_id, user.id)


@router.get("/market", response_model=dict)
def market(
    user: CurrentUser,
    db: DB,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    state: Annotated[list[str] | None, Query()] = None,
    portal: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    return svc.market(db, user.org_id, **_kw(from_, to, state, portal, category))


@router.get("/prices", response_model=dict)
def prices(user: CurrentUser, db: DB, item: str | None = None) -> dict[str, Any]:
    return svc.prices(db, user.org_id, item)


@router.get("/buyers", response_model=dict)
def buyers(
    user: CurrentUser,
    db: DB,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    state: Annotated[list[str] | None, Query()] = None,
    portal: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    return svc.buyers(db, user.org_id, **_kw(from_, to, state, portal, category))


@router.get("/competitors", response_model=dict)
def competitors(user: CurrentUser, db: DB) -> dict[str, Any]:
    return svc.competitors_summary(db, user.org_id)


@router.get("/performance", response_model=dict)
def performance(user: CurrentUser, db: DB) -> dict[str, Any]:
    return svc.performance(db, user.org_id)
