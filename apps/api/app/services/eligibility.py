"""Can we bid? Match a tender's pre-qualification criteria against the company profile (Phase 3, step 3).

Criteria come from the AI extraction (`extracted_fields.clauses.pq`); for tenders read from structured portal data
(GeM bid document) they are built from the turnover / experience / OEM fields. The match itself is plain rules, so it
is free, instant and re-checked whenever the company profile changes. Each criterion gets:
  meet   — the profile shows it is met
  fail   — the profile shows it is not met
  unsure — the profile has no data for it, or it needs a person to judge (similar work, documents, declarations)
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from app.core.config import IST
from app.models import ExtractedFields


@dataclass
class Criterion:
    text: str
    category: str
    amount: float | None = None
    years: float | None = None
    count: int | None = None
    item: str | None = None
    page: int | None = None
    document: str | None = None
    unconfirmed: bool = False
    status: str = "unsure"
    reason: str = ""
    yours: str | None = None  # what the profile says, for the table


@dataclass
class Eligibility:
    overall: str  # eligible | not_eligible | check | unknown
    criteria: list[Criterion] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    profile_gaps: list[str] = field(default_factory=list)
    source: str = "none"  # ai | fields | none

    def as_dict(self) -> dict[str, Any]:
        return {"overall": self.overall, "criteria": [asdict(c) for c in self.criteria], "counts": self.counts,
                "profile_gaps": self.profile_gaps, "source": self.source}


def rupees(v: float | None) -> str:
    if v is None:
        return "—"
    if v >= 1e7:
        return f"₹{v / 1e7:.2f} Cr".replace(".00 ", " ")
    if v >= 1e5:
        return f"₹{v / 1e5:.2f} lakh".replace(".00 ", " ")
    return f"₹{v:,.0f}"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _has(names: list[str], wanted: str) -> str | None:
    """A profile entry that matches the wanted certificate/registration (either contains the other, ignoring punctuation)."""
    w = _norm(wanted)
    if not w:
        return None
    for n in names:
        nn = _norm(str(n))
        if nn and (w in nn or nn in w):
            return str(n)
    return None


def _fy_start(label: Any) -> int | None:
    m = re.search(r"(19|20)\d{2}", str(label or ""))
    return int(m.group(0)) if m else None


# ------------------------------------------------------------------ criteria


def criteria_for(ef: ExtractedFields | None) -> tuple[list[Criterion], str]:
    if ef is None:
        return [], "none"
    pq = (ef.clauses or {}).get("pq")
    if pq:
        keys = Criterion.__dataclass_fields__
        return [Criterion(**{k: v for k, v in c.items() if k in keys and k not in ("status", "reason", "yours")}) for c in pq], "ai"
    out: list[Criterion] = []
    refs = ef.page_refs or {}
    if ef.turnover_req:
        out.append(Criterion(f"Average annual turnover of at least {rupees(float(ef.turnover_req))}", "turnover",
                             amount=float(ef.turnover_req), years=3, page=refs.get("turnover_req")))
    if ef.experience_req:
        m = re.search(r"(\d+)\s*year", ef.experience_req, re.I)
        out.append(Criterion(ef.experience_req, "experience_years" if m and "similar" not in ef.experience_req.lower() else "similar_work",
                             years=float(m.group(1)) if m else None, page=refs.get("experience_req")))
    if ef.oem_required:
        out.append(Criterion("OEM authorisation / manufacturer's certificate required", "oem", page=refs.get("oem_required")))
    if ef.make_in_india_clause:
        out.append(Criterion("Make in India: Class-I / Class-II local supplier declaration", "local_content",
                             page=refs.get("make_in_india_clause")))
    return out, ("fields" if out else "none")


# ------------------------------------------------------------------ matching


def judge(c: Criterion, company: dict[str, Any], now: datetime) -> None:
    turnover = [t for t in (company.get("turnover_per_year") or []) if (t or {}).get("amount")]
    turnover.sort(key=lambda t: _fy_start(t.get("year")) or 0)
    certs = [*(company.get("certifications") or []), *(company.get("registrations") or [])]
    orders = [o for o in (company.get("past_orders") or []) if (o or {}).get("value") or (o or {}).get("title")]

    if c.category == "turnover":
        if not turnover:
            c.reason = "Add your annual turnover in Settings → Company profile."
            return
        n = int(c.years or 3)
        recent = turnover[-n:]
        any_year = bool(re.search(r"\bany\b|\beither\b|\bone of\b", c.text, re.I))
        mine = max(t["amount"] for t in recent) if any_year else sum(t["amount"] for t in recent) / len(recent)
        c.yours = f"{'Best year' if any_year else f'Average of {len(recent)} year(s)'}: {rupees(mine)}"
        if c.amount is None:
            c.reason = "The amount required is not stated; check the document."
            return
        c.status = "meet" if mine >= c.amount else "fail"
        c.reason = f"Required {rupees(c.amount)}" + ("" if len(recent) >= n else f" over {n} years; only {len(recent)} year(s) in your profile")
        if c.status == "meet" and len(recent) < n:
            c.status = "unsure"
        return

    if c.category == "net_worth":
        nw = company.get("net_worth")
        if nw is None:
            c.reason = "Add your net worth in Settings → Company profile."
            return
        c.yours = rupees(float(nw))
        need = c.amount if c.amount is not None else 0.0
        c.status = "meet" if float(nw) >= need and float(nw) > 0 else "fail"
        c.reason = f"Required {rupees(c.amount)}" if c.amount is not None else "Positive net worth required"
        return

    if c.category == "experience_years":
        yib = company.get("years_in_business")
        if yib is None:
            c.reason = "Add years in business in Settings → Company profile."
            return
        c.yours = f"{yib} year(s) in business"
        if c.years is None:
            c.reason = "The number of years is not stated; check the document."
            return
        c.status = "meet" if float(yib) >= c.years else "fail"
        c.reason = f"Required {c.years:g} year(s)"
        return

    if c.category == "similar_work":
        if not orders:
            c.reason = "Add your completed orders (value, year) in Settings → Company profile."
            return
        window = int(c.years or 7)
        since = now.year - window
        ok = [o for o in orders if (o.get("year") is None or int(o.get("year") or 0) >= since)
              and (c.amount is None or float(o.get("value") or 0) >= c.amount)]
        need = c.count or 1
        c.yours = f"{len(ok)} order(s)" + (f" of {rupees(c.amount)}+" if c.amount else "") + f" since {since}"
        if len(ok) >= need:
            c.status = "meet" if c.amount is not None else "unsure"
            c.reason = "Confirm these orders are similar work." if c.amount is not None else "Value per order not stated; check the document."
        else:
            c.status = "fail" if c.amount is not None else "unsure"
            c.reason = f"Needs {need} order(s)" + (f" of at least {rupees(c.amount)}" if c.amount else "") + f" in the last {window} years"
        return

    if c.category in ("certification", "registration"):
        wanted = c.item or c.text
        hit = _has(certs, wanted)
        if hit:
            c.status, c.yours, c.reason = "meet", hit, "In your profile"
        else:
            c.reason = "Not in your profile — add it in Settings → Company profile if you have it."
        return

    if c.category == "oem":
        oems = company.get("oem_authorisations") or []
        hit = next((o for o in oems if _norm(str(o)) and _norm(str(o)) in _norm(f"{c.item or ''} {c.text}")), None)
        if hit:
            c.status, c.yours, c.reason = "meet", hit, "Authorisation in your profile"
        else:
            c.yours = ", ".join(map(str, oems[:3])) or None
            c.reason = "Check you have the OEM's authorisation for the quoted make." if oems else "Add your OEM authorisations in Settings → Company profile."
        return

    if c.category == "msme":
        reg = company.get("msme_registered")
        if reg is None:
            c.reason = "Set MSME / Udyam status in Settings → Company profile."
            return
        c.yours = "MSME registered" if reg else "Not MSME"
        c.status = "meet" if reg else "fail"
        c.reason = "MSE / MSME condition"
        return

    if c.category == "local_content":
        hit = _has(certs, "class i local supplier") or _has(certs, "make in india")
        c.status, c.yours = ("meet", hit) if hit else ("unsure", None)
        c.reason = "Local-content self-declaration needed with the bid."
        return

    c.reason = "Needs a manual check."


GAP_HINTS = {
    "turnover": "annual turnover (last 3 years)", "net_worth": "net worth", "experience_years": "years in business",
    "similar_work": "completed orders (value, year)", "msme": "MSME / Udyam status", "oem": "OEM authorisations",
    "certification": "certifications", "registration": "registrations",
}


def evaluate(ef: ExtractedFields | None, company: dict[str, Any], now: datetime | None = None) -> Eligibility:
    now = now or datetime.now(IST)
    criteria, source = criteria_for(ef)
    if not criteria:
        return Eligibility("unknown", [], {"meet": 0, "fail": 0, "unsure": 0}, [], source)
    gaps: list[str] = []
    for c in criteria:
        judge(c, company, now)
        if c.status == "unsure" and "Settings → Company profile" in c.reason and GAP_HINTS.get(c.category) not in gaps:
            gaps.append(GAP_HINTS.get(c.category, c.category))
        if c.unconfirmed and c.status != "fail":
            c.status = "unsure"
            c.reason = (c.reason + " · " if c.reason else "") + "Amount not found on the cited page — check the document."
    counts = {s: sum(1 for c in criteria if c.status == s) for s in ("meet", "fail", "unsure")}
    overall = "not_eligible" if counts["fail"] else "eligible" if counts["meet"] == len(criteria) else "check"
    return Eligibility(overall, criteria, counts, [g for g in gaps if g], source)
