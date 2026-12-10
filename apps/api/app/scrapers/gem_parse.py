"""Pure parsers for GeM data (no network). Unit-tested in tests/test_gem.py with saved fixtures.

Three inputs:
- a bid row from GeM's public search JSON (`/all-bids-data`)  → `bid_from_doc`
- the bid document PDF text (`/showbidDocument/{id}`)          → `parse_bid_pdf_text`
- the public result page HTML (`/bidding/bid/getBidResultView/{id}`) → `parse_result_html`
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from bs4 import BeautifulSoup

from app.core.config import IST
from app.services.india import canonical_state, state_from_pin, state_in_text
from app.services.normalise import parse_inr

BASE = "https://bidplus.gem.gov.in"


def _first(doc: dict[str, Any], key: str, default: Any = None) -> Any:
    v = doc.get(key)
    if isinstance(v, list):
        return v[0] if v else default
    return default if v is None else v


def gem_datetime(raw: str | None) -> datetime | None:
    """GeM's search JSON writes IST wall-clock times with a misleading 'Z' (its own page renders them in UTC
    to show the IST time). So '2026-12-12T11:00:00Z' means 12 Dec 2026, 11:00 AM IST."""
    if not raw:
        return None
    try:
        return datetime.strptime(raw[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=IST)
    except ValueError:
        return None


def _dmy(raw: str | None) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def _clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip(" ,;")


def _value(s: str | None) -> str | None:
    """A field value, or None for GeM's placeholders ('NA', 'N/a', '-') and for a label caught by mistake."""
    s = _clean(s)
    if not s or s.startswith("/") or s.lower() in {"na", "n/a", "-", "nil", "none"}:
        return None
    return s


# ------------------------------------------------------------------ search rows


@dataclass
class GemBid:
    b_id: str
    bid_number: str
    title: str
    description: str | None
    category: str  # goods|services
    quantity: int | None
    ministry: str | None
    department: str | None
    bid_start_at: datetime | None
    bid_end_at: datetime | None
    cancelled: bool
    tender_type: str  # open|limited|global
    rate_contract: bool
    kind: str  # bid|ra|direct_ra
    parent_bid_number: str | None
    buyer_status: int  # 0 not evaluated, 1 technical, 2 financial, 3 awarded
    single_packet: bool
    has_schedules: bool

    @property
    def doc_url(self) -> str:
        return f"{BASE}/showbidDocument/{self.b_id}"

    @property
    def result_url(self) -> str:
        page = "getSinglePacketResultView" if self.single_packet else "getBidResultView"
        return f"{BASE}/bidding/bid/{page}/{self.b_id}"


def bid_from_doc(doc: dict[str, Any]) -> GemBid:
    items = _clean(_first(doc, "b_category_name", ""))
    detail = _clean(_first(doc, "bd_category_name", ""))
    cat_id = str(_first(doc, "b_cat_id", "") or "")
    is_service = cat_id.startswith("service") or items.lower().startswith(("custom bid for services", "repair and overhauling service"))
    bid_type = int(_first(doc, "b_bid_type", 1) or 1)
    try:
        qty = int(_first(doc, "b_total_quantity"))
    except (TypeError, ValueError):
        qty = None
    tender_type = "global" if _first(doc, "ba_is_global_tendering") == 1 else "limited" if _first(doc, "ba_is_limited_tendering") == 1 else "open"
    return GemBid(
        b_id=str(_first(doc, "b_id")),
        bid_number=str(_first(doc, "b_bid_number", "")),
        title=items or detail or str(_first(doc, "b_bid_number", "")),
        description=detail if detail and detail != items else None,
        category="services" if is_service else "goods",
        quantity=qty,
        ministry=_value(_first(doc, "ba_official_details_minName")),
        department=_value(_first(doc, "ba_official_details_deptName")),
        bid_start_at=gem_datetime(_first(doc, "final_start_date_sort")),
        bid_end_at=gem_datetime(_first(doc, "final_end_date_sort")),
        cancelled=_first(doc, "b_status") in (3, 5),
        tender_type=tender_type,
        rate_contract=_first(doc, "is_rc_bid") == 1,
        kind={2: "ra", 5: "direct_ra"}.get(bid_type, "bid"),
        parent_bid_number=_first(doc, "b_bid_number_parent"),
        buyer_status=int(_first(doc, "b_buyer_status", 0) or 0),
        single_packet=_first(doc, "ba_is_single_packet") == 1,
        has_schedules=int(_first(doc, "b_eval_type", 0) or 0) > 0,
    )


# ------------------------------------------------------------------ bid document PDF


def pdf_text(data: bytes, max_pages: int = 40) -> tuple[str, int]:
    """Extract the English part of a GeM bid PDF as clean lines. Returns (text, page_count)."""
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    raw = "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
    lines = []
    for ln in raw.splitlines():
        ln = re.sub(r"[^\x20-\x7e₹]", "", ln).strip()  # drop the Hindi half of each bilingual label
        if len(re.sub(r"[^A-Za-z0-9]", "", ln)) >= 2:
            lines.append(ln)
    return "\n".join(lines), len(reader.pages)


def _after(text: str, label: str, value: str = r"(.+)") -> str | None:
    m = re.search(label + r"\s*\n" + value, text, flags=re.IGNORECASE)
    return _value(m.group(1)) if m else None


def _block(text: str, label: str, max_lines: int = 4) -> str | None:
    """Value lines after a label, until the next '/Label' line."""
    m = re.search(label + r"\s*\n", text, flags=re.IGNORECASE)
    if not m:
        return None
    out = []
    for ln in text[m.end():].splitlines()[:max_lines]:
        if ln.startswith("/") or re.fullmatch(r"\d+ / \d+", ln):
            break
        out.append(ln)
    return _value(" ".join(out))


def _yes(v: str | None) -> bool | None:
    if v is None:
        return None
    return v.strip().lower().startswith("yes")


def _lakh(v: str | None) -> Decimal | None:
    if not v:
        return None
    m = re.match(r"([\d.,]+)\s*(lakh|crore|cr)?", v, flags=re.IGNORECASE)
    if not m:
        return None
    return parse_inr(m.group(1) + " " + (m.group(2) or "lakh"))


def parse_bid_pdf_text(text: str) -> dict[str, Any]:
    """Fields from a GeM bid document. Every field may be None when the PDF does not state it."""
    out: dict[str, Any] = {}
    out["bid_number"] = _after(text, r"Bid\s*\nNumber\s*\n?:?", r"(GEM/\d{4}/[A-Z]/\d+)")
    out["published_at"] = _dmy(_after(text, r"Dated", r":?\s*(\d{2}-\d{2}-\d{4})"))
    out["bid_end_at"] = _dmy(_after(text, r"Bid End Date/Time", r"(\d{2}-\d{2}-\d{4} \d{2}:\d{2}:\d{2})"))
    out["bid_open_at"] = _dmy(_after(text, r"Bid Opening\s*\nDate/Time", r"(\d{2}-\d{2}-\d{4} \d{2}:\d{2}:\d{2})"))
    validity = _after(text, r"Validity \(From End Date\)", r"(\d+)")
    out["bid_validity_days"] = int(validity) if validity else None
    ministry_or_state = _after(text, r"/Ministry/State Name")
    out["ministry"] = ministry_or_state
    out["department"] = _after(text, r"/Department Name")
    out["organisation"] = _block(text, r"/Organisation Name", 2)
    out["office"] = _after(text, r"/Office Name")
    qty = _after(text, r"/Total Quantity", r"(\d+)")
    out["quantity"] = int(qty) if qty else None
    out["item_category"] = _block(text, r"/Item Category", 6)
    out["type_of_bid"] = _after(text, r"/Type of Bid")

    emd_required = _after(text, r"/EMD Detail\s*\n/Required", r"(Yes|No)")
    emd = _after(text, r"/EMD Amount", r"([\d,]+(?:\.\d+)?)")
    out["emd_amount"] = parse_inr(emd) if emd else (Decimal("0.00") if emd_required and emd_required.lower() == "no" else None)
    value = re.search(r"Estimated Bid Value[^\n]*\n(?:taxes\)\s*\n)?([\d,]+(?:\.\d+)?)\s*\n", text)
    out["tender_value"] = parse_inr(value.group(1)) if value else None

    out["turnover_req"] = _lakh(_after(text, r"Turnover of the bidder \(For the last 3\s*\nFinancial Years\)"))
    out["oem_turnover_req"] = _lakh(_after(text, r"OEM Average Turnover \(Last 3 Years\)"))
    exp = _after(text, r"Years of Past Experience Required for\s*\nsame/similar service", r"(\d+)\s*Year")
    out["experience_years"] = int(exp) if exp else None
    out["mse_relaxation"] = _yes(_after(text, r"MSE Relaxation for (?:Years of|Years Of Experience)\s*\n(?:and\s*\n)?(?:Experience and )?Turnover", r"(Yes|No)"))
    out["startup_relaxation"] = _yes(_after(text, r"Startup\s*(?:\n)?Relaxation for (?:Years of|\s*\n?Years Of Experience)\s*\n?(?:and\s*\n)?(?:Experience and )?(?:Turnover)?", r"(Yes|No)"))
    out["surety_bond"] = bool(re.search(r"in the form of a surety bond", text, flags=re.IGNORECASE))
    out["mii_preference"] = _yes(_after(text, r"/MII Purchase Preference", r"(Yes|No)"))
    out["mse_preference"] = _yes(_after(text, r"/MSE Purchase Preference", r"(Yes|No)"))

    # Delivery state: a state-government buyer names the state; otherwise use the first consignee address.
    state = canonical_state(ministry_or_state)
    consignee = None
    m = re.search(r"Consignees/Reporting Officer and Quantity", text)
    if m:
        consignee = "\n".join(text[m.end():].splitlines()[:25])
        if not state:
            pin = re.search(r"(?<!\d)([1-9]\d{2})\s?(\d{3})(?!\d)", consignee)
            state = state_from_pin(pin.group(1) + pin.group(2)) if pin else None
        if not state:
            state = state_in_text(consignee)
    out["state"] = state
    return out


# ------------------------------------------------------------------ result page


@dataclass
class GemResultRow:
    bidder_name: str
    technical_status: str = "qualified"  # qualified|disqualified|unknown
    rank: int | None = None
    quoted_price: float | None = None
    offered_item: str | None = None
    mse_status: str | None = None
    is_winner: bool = False


@dataclass
class GemResult:
    bid_number: str | None = None
    rows: list[GemResultRow] = field(default_factory=list)
    has_financial: bool = False  # prices + L1/L2 ranks are published
    has_technical: bool = False


_SELLER_LABELS = [
    re.compile(r"\(\s*MSE Social Category\s*:[^)]*\)", re.IGNORECASE),  # "( MSE Social Category:OBC )"
    re.compile(r"\(\s*(MSE|MII|Startup|DPIIT)\s*\)", re.IGNORECASE),  # "(MSE)"
    re.compile(r"\s+Under\s+(PMA|MSE|MII|Startup)\b.*$", re.IGNORECASE),  # "Under PMA"
]


def _seller(name: str) -> str:
    """Seller name without GeM's preference labels, so one company is one competitor."""
    s = _clean(name)
    for rx in _SELLER_LABELS:
        s = rx.sub(" ", s)
    return _clean(s)


def _tech_status(cell: str) -> str:
    s = cell.lower()
    if "disq" in s or "not qualified" in s or "reject" in s:
        return "disqualified"
    if "not evaluated" in s or "pending" in s:
        return "unknown"
    return "qualified"


def parse_result_html(html: str) -> GemResult:
    soup = BeautifulSoup(html, "lxml")
    out = GemResult()
    head = soup.find(string=re.compile(r"(?:BID|RA) DETAILS\s*-\s*GEM/"))
    if head:
        m = re.search(r"(GEM/\d{4}/[A-Z]/\d+)", head)
        out.bid_number = m.group(1) if m else None
    rows: dict[str, GemResultRow] = {}
    for table in soup.find_all("table"):
        trs = table.find_all("tr")
        if not trs:
            continue
        headers = [c.get_text(" ", strip=True).lower() for c in trs[0].find_all(["th", "td"])]
        if not any("seller name" in h for h in headers):
            continue
        name_i = next(i for i, h in enumerate(headers) if "seller name" in h)
        item_i = next((i for i, h in enumerate(headers) if "offered item" in h), None)
        price_i = next((i for i, h in enumerate(headers) if "price" in h), None)
        rank_i = next((i for i, h in enumerate(headers) if h == "rank" or h.startswith("rank")), None)
        status_i = next((i for i, h in enumerate(headers) if h == "status"), None)
        mse_i = next((i for i, h in enumerate(headers) if "mse" in h), None)
        financial = price_i is not None and rank_i is not None
        for tr in trs[1:]:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cells) <= name_i or not cells[name_i].strip():
                continue
            name = _seller(cells[name_i])
            key = name.lower()
            row = rows.setdefault(key, GemResultRow(bidder_name=name))
            if item_i is not None and item_i < len(cells) and not row.offered_item:
                row.offered_item = _clean(cells[item_i])[:200] or None
            if financial:
                out.has_financial = True
                price = parse_inr(re.sub(r"[^\d.,]", "", cells[price_i])) if price_i < len(cells) else None
                row.quoted_price = float(price) if price is not None else None
                rm = re.search(r"L\s*(\d+)", cells[rank_i], flags=re.IGNORECASE) if rank_i < len(cells) else None
                row.rank = int(rm.group(1)) if rm else None
                if status_i is not None and status_i < len(cells):  # single-packet bids: one table with a status
                    row.technical_status = _tech_status(cells[status_i])
            else:
                out.has_technical = True
                if status_i is not None and status_i < len(cells):
                    row.technical_status = _tech_status(cells[status_i])
                if mse_i is not None and mse_i < len(cells):
                    row.mse_status = _clean(cells[mse_i]) or None
    out.rows = sorted(rows.values(), key=lambda r: (r.rank is None, r.rank or 0, r.bidder_name.lower()))
    # Winner: the lowest-ranked bidder that was not disqualified (an L1 can be disqualified in single-packet bids).
    winner = next((r for r in out.rows if r.rank and r.technical_status != "disqualified"), None)
    if winner:
        winner.is_winner = True
    return out


def has_bid_details(html: str) -> bool:
    return "BID DETAILS" in html or "RA DETAILS" in html
