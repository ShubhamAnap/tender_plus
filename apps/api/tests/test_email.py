"""Gmail API sending path, with Google's endpoints mocked (no network)."""

from __future__ import annotations

import base64
from email import message_from_bytes
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.services import email as mail


class FakeGoogle:
    def __init__(self, send_statuses: list[int], token_status: int = 200) -> None:
        self.send_statuses = send_statuses
        self.token_status = token_status
        self.token_calls = 0
        self.sent: list[dict[str, Any]] = []

    def post(self, url: str, **kw: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        if url == mail.GOOGLE_TOKEN_URL:
            self.token_calls += 1
            assert kw["data"]["grant_type"] == "refresh_token"
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, request=req)
            return httpx.Response(200, json={"access_token": f"tok{self.token_calls}", "expires_in": 3599}, request=req)
        assert url == mail.GMAIL_SEND_URL
        status = self.send_statuses.pop(0)
        self.sent.append({"headers": kw["headers"], "raw": kw["json"]["raw"]})
        if status >= 300:
            return httpx.Response(status, json={"error": {"code": status, "message": "boom"}}, request=req)
        return httpx.Response(200, json={"id": "m1"}, request=req)


@pytest.fixture
def gmail(monkeypatch: pytest.MonkeyPatch):
    def make(send_statuses: list[int], token_status: int = 200) -> FakeGoogle:
        fake = FakeGoogle(send_statuses, token_status)
        s = Settings(google_client_id="cid", google_client_secret="sec", google_refresh_token="ref",
                     mail_from="Enertech Tenders <tenders@example.com>", cors_origins="")
        monkeypatch.setattr(mail, "get_settings", lambda: s)
        monkeypatch.setattr(mail.httpx, "post", fake.post)
        monkeypatch.setitem(mail._token, "value", "")
        monkeypatch.setitem(mail._token, "expires", 0.0)
        monkeypatch.setattr(mail.smtplib, "SMTP", lambda *a, **k: pytest.fail("SMTP must not be used"))
        return fake
    return make


def test_gmail_sends_mime_message_and_reuses_token(gmail):
    g = gmail([200, 200])
    mail.send_email(["a@example.com", "b@example.com"], "Hello ₹", "<p>hi</p>")
    mail.send_email(["a@example.com"], "Again", "<p>again</p>")
    assert g.token_calls == 1  # cached access token
    assert g.sent[0]["headers"]["Authorization"] == "Bearer tok1"
    msg = message_from_bytes(base64.urlsafe_b64decode(g.sent[0]["raw"]))
    assert msg["To"] == "a@example.com, b@example.com"
    assert "tenders@example.com" in msg["From"]
    assert msg.is_multipart()


def test_gmail_refreshes_once_on_401(gmail):
    g = gmail([401, 200])
    mail.send_email(["a@example.com"], "x", "<p>x</p>")
    assert g.token_calls == 2
    assert g.sent[1]["headers"]["Authorization"] == "Bearer tok2"


def test_gmail_errors_are_oserrors_with_a_useful_message(gmail):
    gmail([500])
    with pytest.raises(OSError, match="Gmail API error 500: boom"):
        mail.send_email(["a@example.com"], "x", "<p>x</p>")


def test_revoked_refresh_token_explains_the_fix(gmail):
    gmail([], token_status=400)
    with pytest.raises(mail.MailError, match="seed.google_auth"):
        mail.send_email(["a@example.com"], "x", "<p>x</p>")


def test_smtp_saved_in_settings_overrides_gmail(gmail, monkeypatch: pytest.MonkeyPatch):
    used: list[tuple] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            used.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def send_message(self, msg): pass

    g = gmail([])
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    mail.send_email(["a@example.com"], "x", "<p>x</p>", {"host": "smtp.example.com", "port": 2525})
    assert used == [("smtp.example.com", 2525)] and not g.sent
