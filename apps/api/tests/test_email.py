"""E-mail routing, Gmail API sending and the "Connect Gmail" flow. Google is always mocked (no network)."""

from __future__ import annotations

import base64
import json
from email import message_from_bytes
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.config import Settings
from app.services import email as mail
from app.services import gmail


class FakeGoogle:
    def __init__(self, send_statuses: list[int] | None = None, token_status: int = 200) -> None:
        self.send_statuses = send_statuses or []
        self.token_status = token_status
        self.token_calls = 0
        self.sent: list[dict[str, Any]] = []
        self.revoked: list[str] = []

    def post(self, url: str, **kw: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        if url == gmail.GOOGLE_TOKEN_URL:
            self.token_calls += 1
            if kw["data"]["grant_type"] == "authorization_code":
                claims = base64.urlsafe_b64encode(json.dumps({"email": "sender@example.com"}).encode()).decode().rstrip("=")
                return httpx.Response(200, json={"access_token": "a", "refresh_token": "fresh-refresh", "id_token": f"h.{claims}.s"}, request=req)
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, request=req)
            return httpx.Response(200, json={"access_token": f"tok{self.token_calls}", "expires_in": 3599}, request=req)
        if url == gmail.REVOKE_URL:
            self.revoked.append(kw["data"]["token"])
            return httpx.Response(200, request=req)
        assert url == gmail.GMAIL_SEND_URL
        status = self.send_statuses.pop(0)
        self.sent.append({"headers": kw["headers"], "raw": kw["json"]["raw"]})
        if status >= 300:
            return httpx.Response(status, json={"error": {"code": status, "message": "boom"}}, request=req)
        return httpx.Response(200, json={"id": "m1"}, request=req)


@pytest.fixture
def fake_google(monkeypatch: pytest.MonkeyPatch):
    def make(send_statuses: list[int] | None = None, token_status: int = 200) -> FakeGoogle:
        fake = FakeGoogle(send_statuses, token_status)
        monkeypatch.setattr(gmail.httpx, "post", fake.post)
        monkeypatch.setattr(gmail, "_tokens", {})
        return fake
    return make


@pytest.fixture
def route(monkeypatch: pytest.MonkeyPatch):
    """Set the server settings and the in-app integration settings that decide the mail route."""
    def make(org: dict[str, Any] | None = None, **env: Any) -> None:
        s = Settings(cors_origins="", **env)
        monkeypatch.setattr(mail, "get_settings", lambda: s)
        monkeypatch.setattr(mail, "_org_integrations", lambda: dict(org or {}))
        monkeypatch.setattr(mail.smtplib, "SMTP", lambda *a, **k: pytest.fail("SMTP must not be used"))
    return make


APP_GMAIL = {"google_client_id": "cid", "google_client_secret": "sec", "google_refresh_token": "ref", "google_email": "sender@example.com"}
ENV_GMAIL = {"google_client_id": "env-cid", "google_client_secret": "env-sec", "google_refresh_token": "env-ref"}


def test_connected_gmail_sends_mime_message_and_reuses_token(route, fake_google):
    route(APP_GMAIL)
    g = fake_google([200, 200])
    mail.send_email(["a@example.com", "b@example.com"], "Hello ₹", "<p>hi</p>")
    mail.send_email(["a@example.com"], "Again", "<p>again</p>")
    assert g.token_calls == 1  # cached access token
    assert g.sent[0]["headers"]["Authorization"] == "Bearer tok1"
    msg = message_from_bytes(base64.urlsafe_b64decode(g.sent[0]["raw"]))
    assert msg["To"] == "a@example.com, b@example.com"
    assert "sender@example.com" in msg["From"]  # defaults to the connected account
    assert msg.is_multipart()


def test_connected_gmail_wins_over_server_gmail(route):
    route(APP_GMAIL, **ENV_GMAIL)
    cfg = mail.mail_config()
    assert cfg["via"] == "gmail" and cfg["client_id"] == "cid"


def test_server_gmail_used_when_nothing_connected_in_app(route):
    route({}, mail_from="Ops <ops@example.com>", **ENV_GMAIL)
    cfg = mail.mail_config()
    assert cfg["via"] == "gmail" and cfg["refresh_token"] == "env-ref" and cfg["from"] == "Ops <ops@example.com>"


def test_saved_smtp_server_wins_over_gmail(route, monkeypatch: pytest.MonkeyPatch, fake_google):
    used: list[tuple] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            used.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def send_message(self, msg): pass

    route({**APP_GMAIL, "smtp_host": "smtp.example.com", "smtp_port": 2525}, **ENV_GMAIL)
    g = fake_google()
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    mail.send_email(["a@example.com"], "x", "<p>x</p>")
    assert used == [("smtp.example.com", 2525)] and not g.sent


def test_gmail_refreshes_once_on_401(route, fake_google):
    route(APP_GMAIL)
    g = fake_google([401, 200])
    mail.send_email(["a@example.com"], "x", "<p>x</p>")
    assert g.token_calls == 2 and g.sent[1]["headers"]["Authorization"] == "Bearer tok2"


def test_gmail_errors_are_oserrors_with_a_useful_message(route, fake_google):
    route(APP_GMAIL)
    fake_google([500])
    with pytest.raises(OSError, match="Gmail API error 500: boom"):
        mail.send_email(["a@example.com"], "x", "<p>x</p>")


def test_revoked_token_tells_the_user_to_reconnect(route, fake_google):
    route(APP_GMAIL)
    fake_google(token_status=400)
    with pytest.raises(mail.MailError, match="Reconnect Gmail"):
        mail.send_email(["a@example.com"], "x", "<p>x</p>")


# --- Connect Gmail (API) ------------------------------------------------------------------------

def _integrations(client, headers) -> dict[str, Any]:
    r = client.get("/settings/integrations", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["value"]


def test_connect_gmail_flow(client, admin, fake_google):
    g = fake_google()
    # connect needs the client saved first
    client.patch("/settings/integrations", headers=admin, json={"google_client_id": "", "google_client_secret": ""})
    assert client.post("/settings/integrations/google/connect", headers=admin).status_code == 422

    v = client.patch("/settings/integrations", headers=admin, json={"google_client_id": "cid.apps.googleusercontent.com", "google_client_secret": "shh"}).json()["value"]
    assert v["google_client_secret_set"] and v["google_client_secret"] != "shh"  # stored encrypted, shown masked
    assert v["google_redirect_uri"].endswith("/api/settings/integrations/google/callback")
    assert v["google_connected"] is False

    url = client.post("/settings/integrations/google/connect", headers=admin).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["client_id"] == ["cid.apps.googleusercontent.com"] and "gmail.send" in q["scope"][0] and q["access_type"] == ["offline"]

    r = client.get("/settings/integrations/google/callback", params={"state": q["state"][0], "code": "the-code"}, follow_redirects=False)
    assert r.status_code == 303 and "gmail=connected" in r.headers["location"]
    v = _integrations(client, admin)
    assert v["google_connected"] and v["google_email"] == "sender@example.com" and v["mail_via"] == "gmail_app"

    # the refresh token can only be set by the Google callback, never by a PATCH
    client.patch("/settings/integrations", headers=admin, json={"google_refresh_token": "forged", "google_email": "x@y.z"})
    assert _integrations(client, admin)["google_email"] == "sender@example.com"

    assert client.post("/settings/integrations/google/disconnect", headers=admin).status_code == 200
    assert g.revoked == ["fresh-refresh"]
    v = _integrations(client, admin)
    assert not v["google_connected"] and v["mail_via"] == "smtp_server"
    client.patch("/settings/integrations", headers=admin, json={"google_client_id": "", "google_client_secret": ""})


def test_callback_rejects_bad_state_and_cancel(client, admin):
    r = client.get("/settings/integrations/google/callback", params={"state": "forged", "code": "x"}, follow_redirects=False)
    assert r.status_code == 303 and "gmail=error" in r.headers["location"]
    from app.core.security import create_oauth_state

    me = client.get("/auth/me", headers=admin).json()
    r = client.get("/settings/integrations/google/callback", params={"state": create_oauth_state(me["id"]), "error": "access_denied"}, follow_redirects=False)
    assert "cancelled" in parse_qs(urlparse(r.headers["location"]).query)["reason"][0]


def test_only_admins_can_connect_gmail(client, analyst):
    assert client.post("/settings/integrations/google/connect", headers=analyst).status_code == 403
