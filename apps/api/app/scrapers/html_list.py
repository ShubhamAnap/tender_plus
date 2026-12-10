"""Generic HTML tender list (agency websites: JREDA, SECI, custom sources) — Phase 2.

Two ways to read a page:
- CSS selectors saved with a custom source (Sources → Add source): row, title, link, ref_no, deadline, value.
- Automatic: the first <table> whose header names a title column; columns are matched by header text
  (reference / tender ID, title / description, publish date, last / closing / bid submission date).

robots.txt is respected; ≤1 request/second; one GET per list page (no detail pages).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib import robotparser
from urllib.parse import quote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.core.config import IST
from app.services.crawl_guard import CrawlBlocked

USER_AGENT = "Mozilla/5.0 (compatible; TenderPulse/1.0; tender alerts)"


class HtmlListError(RuntimeError):
    pass


@dataclass
class ListRow:
    title: str
    ref_no: str | None
    link: str | None
    published_at: datetime | None
    bid_end_at: datetime | None
    value_text: str | None = None
    other_refs: tuple[str, ...] = ()  # further reference columns (e.g. SECI's GeM bid number)

    @property
    def key(self) -> str:
        """Stable portal id: the reference number, else the detail link, else the title."""
        return (self.ref_no or self.link or self.title)[:200]


class HtmlListClient:
    def __init__(self, base_url: str, min_interval: float = 1.0, client: httpx.Client | None = None) -> None:
        self.base = base_url
        self.min_interval = min_interval
        self.requests = 0
        self.on_request: Any = None
        self._last = 0.0
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}
        self._own = client is None
        self.http = client or httpx.Client(timeout=45, follow_redirects=True, verify=False, headers={"User-Agent": USER_AGENT})

    def __enter__(self) -> HtmlListClient:
        return self

    def __exit__(self, *exc: object) -> None:
        if self._own:
            self.http.close()

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.requests += 1
        if self.on_request:
            self.on_request()

    def allowed(self, url: str) -> bool:
        host = "{0.scheme}://{0.netloc}".format(urlparse(url))
        if host not in self._robots:
            rp: robotparser.RobotFileParser | None = robotparser.RobotFileParser()
            try:
                self._throttle()
                r = self.http.get(host + "/robots.txt")
                if r.status_code == 200 and "text" in r.headers.get("content-type", "text"):
                    rp.parse(r.text.splitlines())
                else:
                    rp = None  # no robots.txt: allowed
            except httpx.HTTPError:
                rp = None
            self._robots[host] = rp
        rp = self._robots[host]
        return rp is None or rp.can_fetch(USER_AGENT, url)

    def get(self, url: str) -> str:
        if not self.allowed(url):
            raise HtmlListError(f"robots.txt of {urlparse(url).netloc} does not allow {url}")
        last: Exception | None = None
        for attempt in range(3):
            self._throttle()
            try:
                r = self.http.get(url)
            except httpx.HTTPError as exc:
                last = exc
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r.text
            if r.status_code == 429 or (r.status_code == 403 and attempt == 2):
                raise CrawlBlocked(f"{urlparse(url).netloc} answered HTTP {r.status_code}")
            if r.status_code == 404:
                raise HtmlListError(f"{url}: HTTP 404 (page moved?)")
            last = HtmlListError(f"HTTP {r.status_code}")
            time.sleep(2 * (attempt + 1))
        raise HtmlListError(f"{url} not reachable: {last}")

    def post_json(self, url: str, body: str) -> Any:
        """ASP.NET page method (UPNEDA): POST JSON, answer {"d": "<json text>"}."""
        if not self.allowed(url):
            raise HtmlListError(f"robots.txt of {urlparse(url).netloc} does not allow {url}")
        self._throttle()
        try:
            r = self.http.post(url, content=body, headers={"Content-Type": "application/json; charset=utf-8"})
        except httpx.HTTPError as exc:
            raise HtmlListError(f"{url} not reachable: {exc}") from exc
        if r.status_code in (403, 429):
            raise CrawlBlocked(f"{urlparse(url).netloc} answered HTTP {r.status_code}")
        if r.status_code != 200:
            raise HtmlListError(f"{url}: HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise HtmlListError(f"{url}: answer is not JSON") from exc


# ------------------------------------------------------------------ parsing

_DATE = re.compile(r"(\d{1,2})[-/.](\d{1,2}|[A-Za-z]{3})[-/.](\d{2,4})(?:\D+(\d{1,2}):(\d{2})\s*([AaPp][Mm])?)?")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def day_first_date(text: str | None, end_of_day: bool = False) -> datetime | None:
    """'07/12/2026', '10-09-2026', '21-Dec-2026 02:00 PM' (Indian sites are day-first) → IST datetime."""
    if not text:
        return None
    m = _DATE.search(text)
    if not m:
        return None
    d, mo, y, hh, mm, ampm = m.groups()
    month = int(mo) if mo.isdigit() else _MONTHS.get(mo.lower()[:3])
    year = int(y) + (2000 if len(y) == 2 else 0)
    if not month:
        return None
    hour, minute = (int(hh), int(mm)) if hh else ((23, 59) if end_of_day else (0, 0))
    if ampm:
        hour = hour % 12 + (12 if ampm.lower() == "pm" else 0)
    try:
        return datetime(year, month, int(d), hour, minute, tzinfo=IST)
    except ValueError:
        return None


COLUMNS = {
    "ref_no": re.compile(r"\bref|tender\s*(id|no)|nit\s*no", re.I),
    "title": re.compile(r"title|description|name of (the )?work|subject|particulars", re.I),
    "published_at": re.compile(r"publi|issue|start|upload", re.I),
    "bid_end_at": re.compile(r"\blast\b|clos|\bdue\b|submission|\bend\b", re.I),
    "value": re.compile(r"\bvalue\b|\bcost\b|\bamount\b", re.I),
}
SERIAL = re.compile(r"^\s*(s|sl|sr)\.?\s*no\.?\s*$|^#$", re.I)


def _cells(tr: Any) -> list[Any]:
    return tr.find_all(["td", "th"])


def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el is not None else ""


def parse_table(html: str, page_url: str) -> list[ListRow]:
    soup = BeautifulSoup(html, "lxml")
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header = [_text(c) for c in _cells(rows[0])]
        cols: dict[str, int] = {}
        extra_refs: list[int] = []
        for i, h in enumerate(header):
            if SERIAL.match(h):
                continue
            if "ref_no" in cols and COLUMNS["ref_no"].search(h) and not COLUMNS["title"].search(h):
                extra_refs.append(i)
                continue
            for key, rx in COLUMNS.items():
                if key not in cols and rx.search(h) and not (key == "ref_no" and COLUMNS["title"].search(h)):
                    cols[key] = i
                    break
        if "title" not in cols:
            continue
        out = []
        for tr in rows[1:]:
            cells = _cells(tr)
            if len(cells) <= cols["title"]:
                continue

            def cell(k: str) -> str | None:
                i = cols.get(k)
                return _text(cells[i]) or None if i is not None and i < len(cells) else None

            title = cell("title")
            if not title:
                continue
            a = tr.find("a", href=True)
            link = urljoin(page_url, a["href"]) if a and not a["href"].startswith(("#", "javascript")) else None
            others = tuple(t for i in extra_refs if i < len(cells) and (t := _text(cells[i])))
            out.append(ListRow(title=title, ref_no=cell("ref_no"), link=link, published_at=day_first_date(cell("published_at")),
                               bid_end_at=day_first_date(cell("bid_end_at"), end_of_day=True), value_text=cell("value"), other_refs=others))
        if out:
            return out
    return []


UPNEDA_METHOD = "https://upneda.org.in/Page/Tender.aspx/GetUIUpdateSection_Finyrwise"
UPNEDA_FILES = "https://upneda.org.in/MediaGallery/Tender/"


def _iso_date_time(day: str | None, clock: str | None, end_of_day: bool = False) -> datetime | None:
    if not day:
        return None
    try:
        d = datetime.strptime(day[:10], "%Y-%m-%d")
    except ValueError:
        return day_first_date(day, end_of_day)
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])?", clock or "")
    hour, minute = (int(m[1]), int(m[2])) if m else ((23, 59) if end_of_day else (0, 0))
    if m and m[3]:
        hour = hour % 12 + (12 if m[3].lower() == "pm" else 0)
    return d.replace(hour=hour, minute=minute, tzinfo=IST)


def parse_upneda(answer: Any) -> list[ListRow]:
    """UPNEDA's tender page fills its table from a page method; the answer is {"d": "[{TenderNoEnglish, ...}]"}."""
    import json

    raw = answer.get("d") if isinstance(answer, dict) else None
    items = json.loads(raw) if isinstance(raw, str) and raw.strip() else []
    out = []
    for it in items:
        title = re.sub(r"\s+", " ", it.get("DetailEnglish") or "").strip()
        if not title:
            continue
        f = (it.get("NewFileName") or "").strip()
        out.append(ListRow(title=title, ref_no=re.sub(r"\s+", " ", it.get("TenderNoEnglish") or "").strip() or None,
                           link=UPNEDA_FILES + quote(f) if f else None,
                           published_at=_iso_date_time(it.get("TenderDate"), it.get("TenderDatetime")),
                           bid_end_at=_iso_date_time(it.get("LastSellDate"), it.get("SumbitionDatetime"), end_of_day=True)))
    return out


def parse_with_selectors(html: str, page_url: str, sel: dict[str, str]) -> list[ListRow]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for row in soup.select(sel["row"]):
        def one(key: str) -> Any:
            return row.select_one(sel[key]) if sel.get(key) else None

        title = _text(one("title"))
        if not title:
            continue
        a = one("link")
        href = a.get("href") if a is not None else None
        out.append(ListRow(title=title, ref_no=_text(one("ref_no")) or None, link=urljoin(page_url, href) if href else None,
                           published_at=None, bid_end_at=day_first_date(_text(one("deadline")), end_of_day=True),
                           value_text=_text(one("value")) or None))
    return out
