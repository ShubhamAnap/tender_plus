from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import IST, get_settings
from app.core.db import SessionLocal
from app.core.errors import install_error_handlers
from app.routers import (
    alerts,
    analytics,
    auth,
    competitors,
    misc,
    reports,
    results,
    results_queue,
    settings,
    sources,
    tenders,
    tracking,
    users,
)
from app.schemas.common import ErrorOut

get_settings().check_production()

app = FastAPI(
    title="TenderPulse API",
    version="0.1.0",
    description="Tender alert & analytics API for Enertech UPS. Used by the web app (via /api) and the mobile app.",
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
install_error_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

for r in (auth, users, tenders, tracking, alerts, results, competitors, analytics, results_queue, sources, settings, reports, misc):
    app.include_router(r.router)


@app.get("/health", tags=["meta"])
def health() -> dict[str, Any]:
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "db": db_ok, "time": datetime.now(IST).isoformat(), "version": app.version}
