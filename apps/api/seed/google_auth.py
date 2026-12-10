"""Headless alternative to Settings -> Integrations -> "Connect Gmail" (the normal way).

Gets a Google refresh token for the GOOGLE_* server environment variables.

Run on your own computer (it opens a browser), from apps/api:

    python -m seed.google_auth

It uses GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET from .env (or asks for them), lets you sign in
with the Google account the e-mails should come from, and prints GOOGLE_REFRESH_TOKEN.
Put that value in .env / Coolify. The only permission requested is "send e-mail on your behalf".
"""

from __future__ import annotations

import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from app.core.config import get_settings
from app.services.gmail import GOOGLE_TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def main() -> None:
    s = get_settings()
    client_id = s.google_client_id or input("GOOGLE_CLIENT_ID: ").strip()
    client_secret = s.google_client_secret or input("GOOGLE_CLIENT_SECRET: ").strip()
    if not client_id or not client_secret:
        sys.exit("Both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are needed (Google Cloud -> Credentials).")

    state = secrets.token_urlsafe(16)
    result: dict[str, Any] = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if "code" not in query and "error" not in query:
                self.send_response(404)
                self.end_headers()
                return
            result.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<h3>TenderPulse: done. You can close this tab and go back to the terminal.</h3>")

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Callback)
    redirect_uri = f"http://127.0.0.1:{server.server_port}"
    url = AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    print("Opening Google sign-in in your browser. Sign in with the account e-mails should be sent from.")
    print(f"If no browser opens, visit:\n{url}\n")
    webbrowser.open(url)
    while not result:
        server.handle_request()
    server.server_close()

    if result.get("state") != state:
        sys.exit("State mismatch; try again.")
    if "error" in result:
        sys.exit(f"Google sign-in was cancelled or refused: {result['error']}")

    resp = httpx.post(GOOGLE_TOKEN_URL, data={
        "code": result["code"],
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }, timeout=15)
    data = resp.json()
    refresh = data.get("refresh_token")
    if resp.status_code != 200 or not refresh:
        sys.exit(f"Google did not return a refresh token: {data}")

    print("Success. Add this to .env (local) or Coolify -> Environment Variables (live):\n")
    print(f"GOOGLE_REFRESH_TOKEN={refresh}\n")
    print("MAIL_FROM must use the same Gmail address you just signed in with (or one of its verified aliases).")


if __name__ == "__main__":
    main()
