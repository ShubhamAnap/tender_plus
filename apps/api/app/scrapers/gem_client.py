"""GeM (bidplus.gem.gov.in) session using a real headless Chromium.

GeM serves a JavaScript browser check before its pages, so plain HTTP clients only get the check page.
A normal headless browser passes it the same way any visitor's browser does. We do NOT disguise the bot,
solve CAPTCHAs or log in: if GeM refuses this browser, the run fails and the Apify fallback can be used.

Politeness (plan §3): at most one request per second, one session at a time, backoff on errors.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from app.services.crawl_guard import CrawlBlocked

BASE ="https://bidplus.gem.gov.in"
LIST_URL = f"{BASE}/all-bids"
DATA_PATH = "/all-bids-data"

_SEARCH_JS = """async ([payload, csrf]) => {
  const body = new URLSearchParams({ payload: JSON.stringify(payload), csrf_bd_gem_nk: csrf });
  const r = await fetch("/all-bids-data", { method: "POST", body, headers: { "X-Requested-With": "XMLHttpRequest" } });
  return { status: r.status, text: await r.text() };
}"""


class GemError(RuntimeError):
    pass


class GemClient:
    """Use as a context manager: `with GemClient() as gem: gem.search("ups")`."""

    def __init__(self, min_interval: float = 1.0, timeout_ms: int = 90_000) -> None:
        self.min_interval = min_interval
        self.timeout_ms = timeout_ms
        self.requests = 0
        self.on_request: Any = None  # crawl guard: daily cap + Stop button
        self._last = 0.0
        self._pw: Any = None
        self._browser: Any = None
        self._ctx: Any = None
        self._page: Any = None
        self._csrf = ""

    # ------------------------------------------------------------ lifecycle

    def __enter__(self) -> GemClient:
        from playwright.sync_api import sync_playwright  # imported lazily: only the worker image ships a browser

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(args=["--disable-dev-shm-usage"])
        self._ctx = self._browser.new_context(locale="en-IN", timezone_id="Asia/Kolkata")
        self._page = self._ctx.new_page()
        self._open_listing()
        return self

    def __exit__(self, *exc: object) -> None:
        for closer in (self._ctx, self._browser):
            try:
                if closer:
                    closer.close()
            except Exception:  # noqa: BLE001
                pass
        if self._pw:
            self._pw.stop()

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.requests += 1
        if self.on_request:
            self.on_request()

    def _open_listing(self) -> None:
        self._throttle()
        self._page.goto(LIST_URL, wait_until="networkidle", timeout=self.timeout_ms)
        m = re.search(r"csrf_bd_gem_nk'?\s*:\s*'([0-9a-f]{16,64})'", self._page.content())
        if not m:
            raise GemError("GeM bid list did not load (no session token found). The site may be down or blocking this server.")
        self._csrf = m.group(1)

    # ------------------------------------------------------------ API

    def search(self, term: str, status: str = "ongoing_bids", page: int = 1, sort: str = "Bid-Start-Date-Latest") -> dict[str, Any]:
        """One page (10 bids) of GeM's public bid search. status: ongoing_bids | bidrastatus.

        Returns {"total": int, "docs": [...]} ; "No data found" is an empty page, not an error.
        """
        payload = {
            "page": page,
            "param": {"searchBid": term, "searchType": "fullText"},
            "filter": {"bidStatusType": status, "byType": "all", "highBidValue": "", "byEndDate": {"from": "", "to": ""}, "sort": sort},
        }
        for attempt in range(3):
            self._throttle()
            res = self._page.evaluate(_SEARCH_JS, [payload, self._csrf])
            if res["status"] == 200:
                try:
                    data = json.loads(res["text"])
                except ValueError:
                    data = {}
                if data.get("code") == 404:
                    return {"total": 0, "docs": []}
                if data.get("code") == 200:
                    r = data["response"]["response"]
                    return {"total": int(r.get("numFound") or 0), "docs": r.get("docs") or []}
            if res["status"] in (400, 404):
                break  # GeM rejects this search text; retrying will not help
            # 403 = session token expired; reload the listing and retry with backoff
            time.sleep(2 * (attempt + 1))
            self._open_listing()
        if res["status"] in (403, 429):
            raise CrawlBlocked(f"GeM answered HTTP {res['status']} three times in a row")
        raise GemError(f"GeM search failed for '{term}' page {page} (HTTP {res['status']}).")

    def get(self, path_or_url: str) -> tuple[int, str, bytes]:
        """GET with the browser's cookies (bid PDFs, result pages). Returns (status, content_type, body)."""
        url = path_or_url if path_or_url.startswith("http") else BASE + path_or_url
        last_exc: Exception | None = None
        for attempt in range(3):
            self._throttle()
            try:
                r = self._ctx.request.get(url, timeout=self.timeout_ms, headers={"Referer": LIST_URL})
                body = r.body()
                ctype = r.headers.get("content-type", "")
                # The browser check can reappear on a long session: refresh it once and retry.
                if r.status == 200 and "text/html" in ctype and b"TSPD" in body[:4000] and len(body) < 80_000:
                    self._open_listing()
                    continue
                if r.status == 429 or (r.status == 403 and attempt == 2):
                    raise CrawlBlocked(f"GeM answered HTTP {r.status} for {url}")
                if r.status == 403:
                    time.sleep(5 * (attempt + 1))
                    self._open_listing()
                    continue
                return r.status, ctype, body
            except CrawlBlocked:
                raise
            except Exception as exc:  # noqa: BLE001 - network hiccup: back off and retry
                last_exc = exc
                time.sleep(2 * (attempt + 1))
        raise GemError(f"GeM download failed: {url} ({last_exc})")
