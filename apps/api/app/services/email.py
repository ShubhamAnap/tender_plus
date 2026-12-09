"""E-mail sending with Jinja2 templates.

Live: the Gmail API with a Google OAuth refresh token (GOOGLE_* settings).
Local dev: SMTP to Mailpit. An SMTP server saved in Settings -> Integrations overrides both.
"""

from __future__ import annotations

import base64
import smtplib
import threading
import time
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from pathlib import Path
from typing import Any

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import Settings, get_settings
from app.services.formatting import days_left, inr_full, inr_short, ist

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


class MailError(OSError):
    """Any failure to send. Subclasses OSError so callers' existing `except OSError` keeps working."""


TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "email"

_env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))
_env.filters["inr"] = inr_full
_env.filters["inr_short"] = inr_short
_env.filters["ist"] = ist
_env.filters["days_left"] = days_left


def render(template: str, **ctx: Any) -> str:
    s = get_settings()
    return _env.get_template(template).render(app_url=s.app_url, **ctx)


def send_email(
    to: list[str],
    subject: str,
    html: str,
    smtp_override: dict[str, Any] | None = None,
) -> None:
    s = get_settings()
    cfg = {
        "host": s.smtp_host,
        "port": s.smtp_port,
        "user": s.smtp_user,
        "password": s.smtp_password,
        "from": s.mail_from,
    }
    override = {k: v for k, v in (smtp_override or {}).items() if v}
    cfg.update(override)
    msg = EmailMessage()
    name, addr = parseaddr(str(cfg["from"]))
    msg["From"] = formataddr((name or "TenderPulse", addr or "alerts@example.com"))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content("This e-mail needs an HTML-capable client. Open TenderPulse: " + s.app_url)
    msg.add_alternative(html, subtype="html")
    if s.use_gmail and not override.get("host"):
        _send_gmail(msg, s)
        return
    with smtplib.SMTP(str(cfg["host"]), int(cfg["port"]), timeout=15) as smtp:
        if cfg.get("user"):
            smtp.starttls()
            smtp.login(str(cfg["user"]), str(cfg["password"]))
        smtp.send_message(msg)


# --- Gmail API ---------------------------------------------------------------------------------

_token_lock = threading.Lock()
_token: dict[str, Any] = {"value": "", "expires": 0.0}


def _google_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]
    err = body.get("error")
    if isinstance(err, dict):  # Gmail API shape
        return str(err.get("message") or err)
    return str(body.get("error_description") or err or body)[:200]


def _access_token(s: Settings, force: bool = False) -> str:
    with _token_lock:
        if not force and _token["value"] and time.time() < _token["expires"] - 60:
            return str(_token["value"])
        try:
            resp = httpx.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": s.google_client_id,
                    "client_secret": s.google_client_secret,
                    "refresh_token": s.google_refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=15,
            )
        except httpx.HTTPError as exc:
            raise MailError(f"Could not reach Google: {exc}") from exc
        if resp.status_code != 200:
            raise MailError(
                f"Google refused the refresh token ({_google_error(resp)}). "
                "Run `python -m seed.google_auth` again and update GOOGLE_REFRESH_TOKEN."
            )
        data = resp.json()
        _token["value"] = data["access_token"]
        _token["expires"] = time.time() + int(data.get("expires_in", 3600))
        return str(_token["value"])


def _send_gmail(msg: EmailMessage, s: Settings) -> None:
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    for attempt in (1, 2):
        token = _access_token(s, force=attempt == 2)
        try:
            resp = httpx.post(GMAIL_SEND_URL, json={"raw": raw}, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        except httpx.HTTPError as exc:
            raise MailError(f"Could not reach Gmail: {exc}") from exc
        if resp.status_code == 401 and attempt == 1:
            continue  # access token expired early; refresh once and retry
        if resp.status_code >= 300:
            raise MailError(f"Gmail API error {resp.status_code}: {_google_error(resp)}")
        return
