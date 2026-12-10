"""Gmail API: send mail with a Google OAuth refresh token, and the browser "Connect Gmail" flow.

Only the `gmail.send` scope is used (plus `openid email` to show which account is connected).
"""

from __future__ import annotations

import base64
import json
import threading
import time
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPES = "openid email https://www.googleapis.com/auth/gmail.send"
CALLBACK_PATH = "/api/settings/integrations/google/callback"


class MailError(OSError):
    """Any failure to send. Subclasses OSError so callers' existing `except OSError` keeps working."""


def redirect_uri(app_url: str) -> str:
    return app_url.rstrip("/") + CALLBACK_PATH


def _google_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]
    err = body.get("error")
    if isinstance(err, dict):  # Gmail API shape
        return str(err.get("message") or err)
    return str(body.get("error_description") or err or body)[:200]


# --- Connect flow (Settings -> Integrations -> Connect Gmail) ------------------------------------

def auth_url(client_id: str, redirect: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "consent",  # always return a refresh token, also on reconnect
        "include_granted_scopes": "true",
        "state": state,
    })


def exchange_code(client_id: str, client_secret: str, code: str, redirect: str) -> tuple[str, str | None]:
    """Returns (refresh_token, email). Raises MailError with a readable reason."""
    try:
        resp = httpx.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        }, timeout=15)
    except httpx.HTTPError as exc:
        raise MailError(f"Could not reach Google: {exc}") from exc
    if resp.status_code != 200:
        raise MailError(_google_error(resp))
    data = resp.json()
    refresh = data.get("refresh_token")
    if not refresh:
        raise MailError("Google did not return a refresh token. Remove TenderPulse at myaccount.google.com/permissions and connect again.")
    return refresh, _email_from_id_token(data.get("id_token"))


def _email_from_id_token(id_token: str | None) -> str | None:
    # Received directly from Google over TLS in the token response, so the payload is trusted as-is.
    if not id_token or id_token.count(".") != 2:
        return None
    part = id_token.split(".")[1]
    try:
        payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except ValueError:
        return None
    email = payload.get("email")
    return str(email) if email else None


def revoke(token: str) -> None:
    try:
        httpx.post(REVOKE_URL, data={"token": token}, timeout=10)
    except httpx.HTTPError:
        pass  # best effort; the token is deleted locally either way


# --- Sending -------------------------------------------------------------------------------------

_token_lock = threading.Lock()
_tokens: dict[str, tuple[str, float]] = {}  # refresh token -> (access token, expiry)


def _access_token(client_id: str, client_secret: str, refresh_token: str, force: bool = False) -> str:
    with _token_lock:
        cached = _tokens.get(refresh_token)
        if not force and cached and time.time() < cached[1] - 60:
            return cached[0]
        try:
            resp = httpx.post(GOOGLE_TOKEN_URL, data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }, timeout=15)
        except httpx.HTTPError as exc:
            raise MailError(f"Could not reach Google: {exc}") from exc
        if resp.status_code != 200:
            raise MailError(
                f"Google refused the Gmail connection ({_google_error(resp)}). "
                "Reconnect Gmail in Settings → Integrations."
            )
        data = resp.json()
        _tokens[refresh_token] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
        return str(data["access_token"])


def send(msg: EmailMessage, client_id: str, client_secret: str, refresh_token: str) -> None:
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    for attempt in (1, 2):
        token = _access_token(client_id, client_secret, refresh_token, force=attempt == 2)
        try:
            resp = httpx.post(GMAIL_SEND_URL, json={"raw": raw}, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        except httpx.HTTPError as exc:
            raise MailError(f"Could not reach Gmail: {exc}") from exc
        if resp.status_code == 401 and attempt == 1:
            continue  # access token expired early; refresh once and retry
        if resp.status_code >= 300:
            raise MailError(f"Gmail API error {resp.status_code}: {_google_error(resp)}")
        return
