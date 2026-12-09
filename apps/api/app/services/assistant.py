"""'Ask TenderPulse' — Phase 0 rule-based interpreter (English / Hindi / Hinglish).

Turns a question like "UPS tenders above ₹50 L in UP closing this week" or
"यूपी में 50 लाख से ऊपर के UPS टेंडर इस हफ्ते" into explorer filters and runs them on real data.
Phase 3 replaces the interpreter with Claude tool calls; the response shape stays the same.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.core.config import IST
from app.schemas.tenders import TenderFilters, TenderListItem
from app.services import settings_store
from app.services.filters import search_tenders

HINDI_TERMS = {
    "यूपीएस": "UPS", "बैटरी": "Battery", "सोलर": "Solar", "सौर": "Solar", "इन्वर्टर": "Inverter", "इनवर्टर": "Inverter",
    "लिथियम": "Lithium", "स्टेबलाइजर": "Stabiliser", "चार्जर": "EV charger", "रूफटॉप": "Solar",
}
STATES = {
    "Uttar Pradesh": ["uttar pradesh", r"\bup\b", "यूपी", "उत्तर प्रदेश"],
    "Jharkhand": ["jharkhand", r"\bjh\b", "झारखंड", "झारखण्ड"],
    "Madhya Pradesh": ["madhya pradesh", r"\bmp\b", "मध्य प्रदेश", "एमपी"],
    "Maharashtra": ["maharashtra", r"\bmh\b", "महाराष्ट्र"],
    "Delhi": ["delhi", "दिल्ली"],
    "Bihar": ["bihar", "बिहार"],
    "Rajasthan": ["rajasthan", "राजस्थान"],
    "Gujarat": ["gujarat", "गुजरात"],
}
PORTALS = {"gem": [r"\bgem\b", "जेम"], "cppp": [r"\bcppp\b"], "seci": [r"\bseci\b"], "upneda": ["upneda"], "jreda": ["jreda"]}
UNITS = {"cr": 1e7, "crore": 1e7, "crores": 1e7, "करोड़": 1e7, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "लाख": 1e5, "k": 1e3, "thousand": 1e3, "हजार": 1e3}
_AMOUNT = r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|l|k|thousand|करोड़|लाख|हजार)?"
ABOVE = r"(?:above|over|more than|greater than|min(?:imum)?|>=?|se upar|se zyada|से ऊपर|से ज्यादा|से अधिक)"
BELOW = r"(?:below|under|less than|upto|up to|max(?:imum)?|<=?|se kam|se neeche|से कम|तक)"


def _amount(num: str, unit: str | None) -> float:
    return float(num) * UNITS.get((unit or "").lower(), 1)


def interpret(question: str, dictionary: dict[str, Any]) -> tuple[TenderFilters, dict[str, Any]]:
    q = question.strip()
    low = q.lower()
    seen: dict[str, Any] = {}
    f = TenderFilters()

    # Keywords from the company dictionary (terms + synonyms) and Hindi product words.
    kws: list[str] = []
    for p in dictionary.get("products", []):
        for term in [p["term"], *p.get("synonyms", [])]:
            if re.search(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])", low) and p["term"] not in kws:
                kws.append(p["term"])
    for hi, en in HINDI_TERMS.items():
        if hi in q and en not in kws:
            kws.append(en)
    if kws:
        f.keywords = kws
        f.match_mode = "any"
        seen["keywords"] = kws

    states = [name for name, pats in STATES.items() if any(re.search(pat, low) if pat.startswith("\\b") else pat in low for pat in pats)]
    if states:
        f.state = states
        seen["states"] = states

    if re.search(r"non[- ]?gem", low):
        f.gem = False
        seen["gem"] = False
    else:
        portals = [code for code, pats in PORTALS.items() if any(re.search(p, low) if p.startswith("\\b") else p in low for p in pats)]
        if portals:
            f.portal = portals
            seen["portals"] = portals

    m = re.search(ABOVE + r"\s*" + _AMOUNT, low) or re.search(_AMOUNT + r"\s*" + ABOVE, low)
    if m:
        num, unit = (m.group(1), m.group(2))
        f.min_value = _amount(num, unit)
        seen["min_value"] = f.min_value
    m = re.search(BELOW + r"\s*" + _AMOUNT, low) or re.search(_AMOUNT + r"\s*" + BELOW, low)
    if m and m.group(1):
        f.max_value = _amount(m.group(1), m.group(2))
        seen["max_value"] = f.max_value

    today = datetime.now(IST).date()
    if re.search(r"today|aaj|आज", low):
        f.deadline_from, f.deadline_to = today, today
        seen["deadline"] = "today"
    elif re.search(r"tomorrow|\bkal\b|कल", low):
        f.deadline_from, f.deadline_to = today, today + timedelta(days=1)
        seen["deadline"] = "by tomorrow"
    elif re.search(r"this week|is hafte|is week|इस हफ्ते|इस सप्ताह|7 days|7 din", low):
        f.deadline_from, f.deadline_to = today, today + timedelta(days=7)
        seen["deadline"] = "within 7 days"
    elif re.search(r"this month|is mahine|इस महीने|30 days", low):
        f.deadline_from, f.deadline_to = today, today + timedelta(days=30)
        seen["deadline"] = "within 30 days"
    else:
        m = re.search(r"next (\d{1,2}) days|(\d{1,2}) din", low)
        if m:
            n = int(m.group(1) or m.group(2))
            f.deadline_from, f.deadline_to = today, today + timedelta(days=n)
            seen["deadline"] = f"within {n} days"

    if re.search(r"msme", low):
        f.msme_exempt = True
        seen["msme_exempt"] = True
    if re.search(r"startup", low):
        f.startup_exempt = True
        seen["startup_exempt"] = True
    if re.search(r"tracked|track kiye|मेरे ट्रैक", low):
        f.tracked = True
        seen["tracked"] = True
    if re.search(r"closed|awarded|result|archive|बंद", low):
        f.tab = "archive"
        seen["tab"] = "archive"
    else:
        f.tab = "live"
        seen["tab"] = "live"
    if not kws and not states and "min_value" not in seen and "deadline" not in seen:
        # Fallback: free-text search on the remaining words.
        words = re.sub(r"[^\w\s]", " ", low)
        stop = {"show", "me", "tenders", "tender", "all", "the", "of", "for", "in", "find", "list", "please", "ke", "ki", "ka", "mein", "dikhao"}
        text = " ".join(w for w in words.split() if w not in stop)
        if text:
            f.q = text
            seen["q"] = text
    return f, seen


def _inr_short(v: float) -> str:
    return f"₹{v / 1e7:.2f} Cr".replace(".00", "") if v >= 1e7 else f"₹{v / 1e5:.2f} L".replace(".00", "")


def ask(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, question: str) -> dict[str, Any]:
    dictionary = settings_store.get_raw(db, org_id, "keywords")
    f, seen = interpret(question, dictionary)
    items, total = search_tenders(db, f, org_id, sort="deadline", page_size=10, user_id=user_id)
    parts = []
    if seen.get("keywords"):
        parts.append(", ".join(seen["keywords"]))
    parts.append("tenders" if seen.get("tab") != "archive" else "closed tenders")
    if seen.get("states"):
        parts.append("in " + ", ".join(seen["states"]))
    if seen.get("portals"):
        parts.append("on " + ", ".join(p.upper() for p in seen["portals"]))
    if seen.get("gem") is False:
        parts.append("outside GeM")
    if seen.get("min_value"):
        parts.append("above " + _inr_short(seen["min_value"]))
    if seen.get("max_value"):
        parts.append("up to " + _inr_short(seen["max_value"]))
    if seen.get("deadline"):
        parts.append("closing " + seen["deadline"])
    desc = " ".join(parts)
    if total:
        answer = f"I found {total} {desc}." + (" Here are the 10 closing soonest." if total > 10 else "")
    else:
        answer = f"I couldn't find any {desc}. Try a wider value range or a longer deadline window."

    params: list[tuple[str, str]] = []
    for k, v in f.model_dump(exclude_defaults=True).items():
        if isinstance(v, list):
            params.extend((k, str(x)) for x in v)
        else:
            params.append((k, str(v).lower() if isinstance(v, bool) else str(v)))
    return {
        "answer": answer,
        "interpreted": seen,
        "tenders": items,
        "total": total,
        "mode": "demo-rules",
        "explore_url": "/tenders?" + urlencode(params),
    }


__all__ = ["ask", "interpret", "TenderListItem"]
