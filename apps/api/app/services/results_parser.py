"""Parse saved result / AOC pages (uploaded HTML) into bidder rows (section 7.9).

Works on any page with a table whose header mentions a bidder/seller and a price.
Portal-specific parsers (CPPP/NIC/GeM) arrive in Phase 4; this generic parser covers the demo flow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from app.services.normalise import parse_inr

BIDDER_HINTS = ("bidder", "seller", "vendor", "firm", "company", "name of")
PRICE_HINTS = ("quoted", "price", "amount", "value", "rate", "total")
RANK_HINTS = ("rank", "position", "l1", "status of", "ranking")
STATUS_HINTS = ("technical", "status", "qualified", "evaluation")


@dataclass
class ParsedBid:
    rank: int | None
    bidder_name: str
    quoted_price: float | None
    technical_status: str = "qualified"


@dataclass
class ParseResult:
    rows: list[ParsedBid] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _find_col(headers: list[str], hints: tuple[str, ...], exclude: set[int]) -> int | None:
    for i, h in enumerate(headers):
        if i in exclude:
            continue
        if any(x in h for x in hints):
            return i
    return None


def _rank(raw: str) -> int | None:
    m = re.search(r"l\s*-?\s*(\d+)", raw.lower()) or re.search(r"^\s*(\d+)\s*$", raw)
    return int(m.group(1)) if m else None


def parse_result_html(html: str) -> ParseResult:
    soup = BeautifulSoup(html, "lxml")
    out = ParseResult()
    best = None
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header_cells = rows[0].find_all(["th", "td"])
        headers = [c.get_text(" ", strip=True).lower() for c in header_cells]
        bidder_i = _find_col(headers, BIDDER_HINTS, set())
        price_i = _find_col(headers, PRICE_HINTS, {bidder_i} if bidder_i is not None else set())
        if bidder_i is None or price_i is None:
            continue
        best = (rows, headers, bidder_i, price_i)
        break
    if best is None:
        out.warnings.append("No table with bidder and price columns was found in this page.")
        return out

    rows, headers, bidder_i, price_i = best
    used = {bidder_i, price_i}
    rank_i = _find_col(headers, RANK_HINTS, used)
    status_i = _find_col(headers, STATUS_HINTS, used | ({rank_i} if rank_i is not None else set()))
    for tr in rows[1:]:
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) <= max(bidder_i, price_i):
            continue
        name = re.sub(r"\s+", " ", cells[bidder_i]).strip()
        if not name:
            continue
        price = parse_inr(cells[price_i])
        rank = _rank(cells[rank_i]) if rank_i is not None and rank_i < len(cells) else None
        status = "qualified"
        if status_i is not None and status_i < len(cells):
            s = cells[status_i].lower()
            if "disq" in s or "not qualified" in s or "reject" in s:
                status = "disqualified"
        out.rows.append(ParsedBid(rank, name, float(price) if price is not None else None, status))

    if not out.rows:
        out.warnings.append("The result table was found but contained no bidder rows.")
        return out
    if all(r.rank is None for r in out.rows):
        out.warnings.append("No rank column found — ranks were assigned by ascending price.")
        priced = sorted((r for r in out.rows if r.quoted_price is not None and r.technical_status == "qualified"), key=lambda r: r.quoted_price or 0)
        for i, r in enumerate(priced, start=1):
            r.rank = i
    if any(r.quoted_price is None for r in out.rows):
        out.warnings.append("Some rows have no readable price — please check them before saving.")
    out.rows.sort(key=lambda r: (r.rank is None, r.rank or 0))
    return out
