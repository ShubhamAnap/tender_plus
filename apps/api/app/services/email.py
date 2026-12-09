"""SMTP e-mail sending with Jinja2 templates (Mailpit in dev)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import get_settings
from app.services.formatting import days_left, inr_full, inr_short, ist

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
    if smtp_override:
        cfg.update({k: v for k, v in smtp_override.items() if v})
    msg = EmailMessage()
    name, addr = parseaddr(str(cfg["from"]))
    msg["From"] = formataddr((name or "TenderPulse", addr or "alerts@example.com"))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content("This e-mail needs an HTML-capable client. Open TenderPulse: " + s.app_url)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(str(cfg["host"]), int(cfg["port"]), timeout=15) as smtp:
        if cfg.get("user"):
            smtp.starttls()
            smtp.login(str(cfg["user"]), str(cfg["password"]))
        smtp.send_message(msg)
