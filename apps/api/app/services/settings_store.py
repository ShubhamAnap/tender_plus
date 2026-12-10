"""Organisation settings stored in app_setting (JSONB) with defaults and encrypted secrets."""

from __future__ import annotations

import copy
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models import AppSetting
from app.services.relevance import DEFAULT_DICTIONARY

DEFAULTS: dict[str, dict[str, Any]] = {
    "company": {
        "company_name": "Enertech UPS Pvt Ltd",
        "turnover_per_year": [],  # [{year: "2024-25", amount: 0}]
        "years_in_business": None,
        "msme_registered": None,
        "certifications": [],  # ["ISO 9001", "BIS", "MNRE empanelment"]
        "oem_authorisations": [],
        "product_categories": [],
        "past_project_values": [],
        "net_worth": None,  # latest audited net worth, ₹
        "past_orders": [],  # [{title, buyer, value, year}] completed supply/work orders, for "similar work" criteria
        "registrations": [],  # ["GST", "PAN", "Udyam", "NSIC", "EPF", "ESI", "Electrical contractor licence"]
    },
    "keywords": DEFAULT_DICTIONARY,
    "integrations": {
        "google_client_id": "",  # Gmail sending (Connect Gmail); secret + refresh token are encrypted
        "google_client_secret": "",
        "google_refresh_token": "",
        "google_email": "",  # the connected account, shown in the UI
        "smtp_host": "",
        "smtp_port": None,
        "smtp_user": "",
        "smtp_password": "",
        "mail_from": "",
        "anthropic_api_key": "",
        "openai_api_key": "",  # AI extraction provider chosen for go-live (Phase 2)
        "openai_model": "gpt-4.1-mini",  # any chat model with JSON-schema output; prices below if not in the built-in table
        "ai_monthly_budget_inr": 1000,  # AI stops for the month once this is spent (0 = AI off)
        "ai_auto_extract": True,
        "ai_relevance_check": True,  # AI second opinion on keyword matches; not-relevant ones are left out of alerts  # read relevant open tenders automatically once their documents are read
        "ai_price_in_usd_per_m": None,  # override: USD per 1M input tokens
        "ai_price_out_usd_per_m": None,  # override: USD per 1M output tokens
        "usd_inr": 88,
        "apify_token": "",
        "apify_gem_actor": "",  # e.g. "username/gem-bids-scraper"
        "apify_gem_mode": "off",  # off | fallback (when our own GeM fetch fails) | only
        "apify_max_items": 200,  # per run; also caps the spend
        "apify_gem_input": "",  # optional JSON input template ({{terms}}, {{max_items}})
        "whatsapp_provider": "",  # optional, non-blocking channel (plan §7.11)
        "whatsapp_api_key": "",
        "whatsapp_sender": "",
        "webhook_url": "",
    },
    "scraping": {"paused": False, "paused_by": "", "paused_at": None, "daily_request_cap": 3000},
    "data_export": {
        "default_columns": ["ref_no", "title", "buyer", "portal", "state", "tender_value", "emd_amount", "bid_end_at", "status", "source_url"],
        "weekly_report_enabled": False,
        "weekly_report_recipients": [],
        "retention_days": 1095,
    },
}

SECRET_FIELDS = {"integrations": {"smtp_password", "anthropic_api_key", "openai_api_key", "apify_token", "whatsapp_api_key", "google_client_secret", "google_refresh_token"}}


def _row(db: Session, org_id: uuid.UUID, key: str) -> AppSetting | None:
    return db.scalar(select(AppSetting).where(AppSetting.org_id == org_id, AppSetting.key == key))


def get_raw(db: Session, org_id: uuid.UUID, key: str) -> dict[str, Any]:
    base = copy.deepcopy(DEFAULTS.get(key, {}))
    row = _row(db, org_id, key)
    if row:
        base.update(row.value or {})
    return base


def get_public(db: Session, org_id: uuid.UUID, key: str) -> dict[str, Any]:
    """Settings for the UI: secrets are decrypted only to be masked."""
    value = get_raw(db, org_id, key)
    for f in SECRET_FIELDS.get(key, set()):
        enc = value.get(f)
        plain = decrypt_secret(enc) if enc else None
        value[f] = mask_secret(plain)
        value[f + "_set"] = bool(plain)
    return value


def get_secret(db: Session, org_id: uuid.UUID, key: str, field: str) -> str | None:
    enc = get_raw(db, org_id, key).get(field)
    return decrypt_secret(enc) if enc else None


def update(db: Session, org_id: uuid.UUID, key: str, patch: dict[str, Any], is_demo: bool = False) -> dict[str, Any]:
    row = _row(db, org_id, key)
    current = dict(row.value) if row else {}
    secrets = SECRET_FIELDS.get(key, set())
    for k, v in patch.items():
        if k.endswith("_set"):
            continue
        if k in secrets:
            if v is None:
                continue  # not sent: keep the stored secret
            if v == "":
                current.pop(k, None)  # explicit clear
                continue
            if isinstance(v, str) and "••••" in v:
                continue  # unchanged masked value sent back by the UI
            current[k] = encrypt_secret(str(v))
        else:
            current[k] = v
    if row is None:
        row = AppSetting(org_id=org_id, key=key, value=current, is_demo=is_demo)
        db.add(row)
    else:
        row.value = current
    db.flush()
    return get_public(db, org_id, key)
