"""Dictionary-based relevance scoring (section 7.3). Claude Haiku re-scoring arrives in Phase 3."""

from __future__ import annotations

import re
from typing import Any

DEFAULT_DICTIONARY: dict[str, Any] = {
    "products": [
        {"term": "UPS", "synonyms": ["online ups", "uninterruptible power supply", "ups system"], "weight": 30},
        {"term": "Inverter", "synonyms": ["hybrid inverter", "solar inverter", "pcu", "power conditioning unit"], "weight": 25},
        {"term": "Battery", "synonyms": ["smf", "vrla", "battery bank", "tubular battery", "batteries"], "weight": 25},
        {"term": "Lithium", "synonyms": ["lifepo4", "li-ion", "lithium ion", "lithium iron phosphate"], "weight": 30},
        {"term": "BESS", "synonyms": ["energy storage", "battery energy storage", "ess"], "weight": 35},
        {"term": "Solar", "synonyms": ["pv", "photovoltaic", "rooftop", "off-grid", "on-grid", "solar power plant", "spv"], "weight": 25},
        {"term": "Charge controller", "synonyms": ["mppt", "solar charge controller"], "weight": 15},
        {"term": "Power backup", "synonyms": ["backup power", "power back-up"], "weight": 15},
        {"term": "Stabiliser", "synonyms": ["stabilizer", "servo", "servo stabiliser", "voltage stabilizer"], "weight": 15},
        {"term": "Isolation transformer", "synonyms": ["transformer isolation"], "weight": 15},
        {"term": "EV charger", "synonyms": ["ev charging", "electric vehicle charger", "charging station"], "weight": 20},
    ],
    "negative": ["civil work only", "painting", "catering", "housekeeping", "manpower", "furniture", "stationery"],
}


def _terms(entry: dict[str, Any]) -> list[str]:
    return [entry["term"].lower(), *[s.lower() for s in entry.get("synonyms", [])]]


def _hit(term: str, text: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None


def score_text(title: str, description: str | None, dictionary: dict[str, Any] | None = None) -> tuple[int, list[str]]:
    """Return (score 0..100, matched product terms)."""
    d = dictionary or DEFAULT_DICTIONARY
    t = title.lower()
    body = (description or "").lower()
    score = 0.0
    matched: list[str] = []
    for entry in d.get("products", []):
        terms = _terms(entry)
        w = float(entry.get("weight", 20))
        if any(_hit(x, t) for x in terms):
            score += w * 2.2
            matched.append(entry["term"])
        elif any(_hit(x, body) for x in terms):
            score += w * 1.0
            matched.append(entry["term"])
    if matched:
        score += 20  # any core-product match is at least moderately relevant
        # GeM titles are item lists ("Sofa, Table, Inverter, Lamp, ..."). One matching item among many is
        # a weak signal, so scale by the share of items that mention one of our products.
        items = [x.strip() for x in re.split(r",(?![^()]*\))", t) if x.strip()]
        if len(items) >= 3:
            all_terms = [x for e in d.get("products", []) for x in _terms(e)]
            hits = sum(1 for it in items if any(_hit(x, it) for x in all_terms))
            score *= max(0.3, hits / len(items))
    for neg in d.get("negative", []):
        if _hit(neg.lower(), t):
            score -= 40
    return max(0, min(100, round(score))), matched


def combined_score(keyword: int, ai_relevant: bool | None, ai_score: int | None) -> int:
    """Keyword score until the AI (or a user) has judged the tender; then the verdict decides."""
    if ai_relevant is None:
        return keyword
    if ai_relevant is False:
        return min(keyword, 10)
    return max(0, min(100, round(0.4 * keyword + 0.6 * (ai_score if ai_score is not None else 80))))


def matched_keywords(keywords: list[str], title: str, description: str | None = None) -> list[str]:
    text = (title + " " + (description or "")).lower()
    return [k for k in keywords if k and k.lower() in text]
