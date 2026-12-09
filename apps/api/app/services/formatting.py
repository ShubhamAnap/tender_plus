"""India-specific formatting for e-mails and Excel."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.core.config import IST


def inr_full(value: Decimal | float | int | None) -> str:
    """₹12,45,000 (Indian digit grouping)."""
    if value is None:
        return "—"
    n = int(round(float(value)))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{sign}₹{s}"


def inr_short(value: Decimal | float | int | None) -> str:
    """₹12.45 L / ₹3.2 Cr."""
    if value is None:
        return "—"
    v = float(value)
    if abs(v) >= 1e7:
        return f"₹{v / 1e7:.2f} Cr".replace(".00 ", " ")
    if abs(v) >= 1e5:
        return f"₹{v / 1e5:.2f} L".replace(".00 ", " ")
    return inr_full(v)


def ist(dt: datetime | None) -> str:
    """09 Dec 2026, 3:00 PM IST."""
    if dt is None:
        return "—"
    d = dt.astimezone(IST)
    return d.strftime("%d %b %Y, ") + d.strftime("%I:%M %p").lstrip("0") + " IST"


def days_left(dt: datetime | None, now: datetime | None = None) -> int | None:
    if dt is None:
        return None
    now = now or datetime.now(IST)
    return (dt.astimezone(IST).date() - now.astimezone(IST).date()).days
