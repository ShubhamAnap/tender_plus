"""E-mail sending with Jinja2 templates.

Which mail route is used, first match wins:
1. An SMTP server saved in Settings -> Integrations.
2. The Gmail account connected in Settings -> Integrations ("Connect Gmail").
3. GOOGLE_* in the server environment (headless alternative, see seed/google_auth.py).
4. SMTP from the environment: Mailpit in local development.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import DEFAULT_ORG_ID, get_settings
from app.services import gmail
from app.services.formatting import days_left, inr_full, inr_short, ist
from app.services.gmail import MailError

__all__ = ["MailError", "mail_config", "render", "send_email"]

log = logging.getLogger(__name__)

TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "email"

_env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))
_env.filters["inr"] = inr_full
_env.filters["inr_short"] = inr_short
_env.filters["ist"] = ist
_env.filters["days_left"] = days_left


def render(template: str, **ctx: Any) -> str:
    s = get_settings()
    return _env.get_template(template).render(app_url=s.app_url, **ctx)


def _org_integrations() -> dict[str, Any]:
    """Mail settings saved in the app (decrypted). Empty if the database is unreachable."""
    from app.core.db import SessionLocal
    from app.services import settings_store as store

    try:
        with SessionLocal() as db:
            raw = store.get_raw(db, DEFAULT_ORG_ID, "integrations")
            out = {k: raw.get(k) for k in ("smtp_host", "smtp_port", "smtp_user", "mail_from", "google_client_id", "google_email")}
            for k in ("smtp_password", "google_client_secret", "google_refresh_token"):
                out[k] = store.get_secret(db, DEFAULT_ORG_ID, "integrations", k)
            return out
    except Exception:  # noqa: BLE001 - never let a settings lookup break sending
        log.warning("Could not read mail settings from the database; using server settings", exc_info=True)
        return {}


def mail_config() -> dict[str, Any]:
    """The route the next e-mail will take: {"via": "smtp" | "gmail", ...}."""
    s = get_settings()
    org = _org_integrations()
    if org.get("smtp_host"):
        cfg: dict[str, Any] = {
            "via": "smtp", "host": org["smtp_host"], "port": org.get("smtp_port") or 587,
            "user": org.get("smtp_user") or "", "password": org.get("smtp_password") or "",
        }
    elif org.get("google_client_id") and org.get("google_client_secret") and org.get("google_refresh_token"):
        cfg = {
            "via": "gmail", "client_id": org["google_client_id"], "client_secret": org["google_client_secret"],
            "refresh_token": org["google_refresh_token"], "account": org.get("google_email"),
        }
    elif s.use_gmail:
        cfg = {
            "via": "gmail", "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "refresh_token": s.google_refresh_token, "account": None,
        }
    else:
        cfg = {"via": "smtp", "host": s.smtp_host, "port": s.smtp_port, "user": s.smtp_user, "password": s.smtp_password}
    default_from = s.mail_from
    if cfg["via"] == "gmail" and cfg.get("account"):
        default_from = f"TenderPulse <{cfg['account']}>"
    cfg["from"] = org.get("mail_from") or default_from
    return cfg


def send_email(to: list[str], subject: str, html: str) -> None:
    s = get_settings()
    cfg = mail_config()
    msg = EmailMessage()
    name, addr = parseaddr(str(cfg["from"]))
    msg["From"] = formataddr((name or "TenderPulse", addr or "alerts@example.com"))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content("This e-mail needs an HTML-capable client. Open TenderPulse: " + s.app_url)
    msg.add_alternative(html, subtype="html")
    if cfg["via"] == "gmail":
        gmail.send(msg, cfg["client_id"], cfg["client_secret"], cfg["refresh_token"])
        return
    try:
        with smtplib.SMTP(str(cfg["host"]), int(cfg["port"]), timeout=15) as smtp:
            if cfg.get("user"):
                smtp.starttls()
                smtp.login(str(cfg["user"]), str(cfg["password"]))
            smtp.send_message(msg)
    except smtplib.SMTPException as exc:
        raise MailError(f"SMTP error: {exc}") from exc
