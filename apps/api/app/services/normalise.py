"""Normalisation helpers: Indian amounts, bidder names, dates."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.core.config import IST

_UNITS = {
    "crore": Decimal(10_000_000),
    "crores": Decimal(10_000_000),
    "cr": Decimal(10_000_000),
    "lakh": Decimal(100_000),
    "lakhs": Decimal(100_000),
    "lac": Decimal(100_000),
    "lacs": Decimal(100_000),
    "l": Decimal(100_000),
    "thousand": Decimal(1000),
    "k": Decimal(1000),
}
_AMOUNT_RE = re.compile(r"(-?\d[\d,]*(?:\.\d+)?)\s*([a-zA-Z]+)?")


def parse_inr(raw: str | float | int | Decimal | None) -> Decimal | None:
    """Parse "Rs. 1.5 Lakh", "₹ 2,00,000", "1.2 Cr", "INR 45000/-" into a Decimal of rupees."""
    if raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)):
        return Decimal(str(raw))
    s = raw.strip().lower()
    if not s or s in {"-", "na", "n/a", "nil"}:
        return None
    s = s.replace("₹", " ").replace("rs.", " ").replace("rs", " ").replace("inr", " ").replace("/-", " ")
    m = _AMOUNT_RE.search(s)
    if not m:
        return None
    try:
        value = Decimal(m.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    unit = (m.group(2) or "").rstrip(".")
    if unit in _UNITS:
        value *= _UNITS[unit]
    return value.quantize(Decimal("0.01"))


_BIDDER_NOISE = re.compile(
    r"\b(m/s|m s|messrs|pvt|private|ltd|limited|llp|inc|co|company|corporation|corp|india|the)\b"
)


def normalise_bidder_name(name: str) -> str:
    """Strip "M/s", "Pvt", "Private", "Ltd", "Limited", punctuation and case (section 7.6)."""
    s = name.lower().replace("m/s.", "m/s ").replace("&", " and ")
    s = _BIDDER_NOISE.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def normalise_org_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    return re.sub(r"\s+", " ", s).strip()


_DATE_FORMATS = ("%d-%b-%Y %I:%M %p", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")


def parse_ist_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None
