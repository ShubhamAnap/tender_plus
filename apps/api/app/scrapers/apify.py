"""Apify fallback feed (optional, paid — off until a token and an actor are set in Settings → Integrations).

Runs an Apify actor synchronously (`run-sync-get-dataset-items`) and maps whatever it returns to GeM bids.
Actors differ in their output, so the mapper is tolerant: it accepts raw GeM search rows (b_bid_number …) or
flat items with common names (bidNumber / bid_no, title / items, endDate …). Rows it cannot read are skipped.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from app.core.config import IST
from app.scrapers.gem_parse import GemBid, bid_from_doc, gem_datetime

API = "https://api.apify.com/v2"
BID_NO = re.compile(r"GEM/\d{4}/[A-Z]/\d+", re.I)
DOC_ID = re.compile(r"/show(?:bid|ra|directra)?[Dd]ocument(?:Pdf)?/(\d+)")


class ApifyError(RuntimeError):
    pass


@dataclass
class ApifyConfig:
    token: str
    actor: str
    mode: str = "off"  # off | fallback | only
    max_items: int = 200
    input_template: str = ""  # JSON; "{{terms}}" and "{{max_items}}" are filled in

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.actor and self.mode in ("fallback", "only"))


def build_input(cfg: ApifyConfig, terms: list[str]) -> dict[str, Any]:
    if cfg.input_template.strip():
        raw = cfg.input_template.replace('"{{terms}}"', json.dumps(terms)).replace("{{terms}}", json.dumps(terms))
        raw = raw.replace('"{{max_items}}"', str(cfg.max_items)).replace("{{max_items}}", str(cfg.max_items))
        try:
            out = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ApifyError(f"Apify input template is not valid JSON: {exc}") from exc
        if not isinstance(out, dict):
            raise ApifyError("Apify input template must be a JSON object")
        return out
    return {"keywords": terms, "searchTerms": terms, "maxItems": cfg.max_items}


def run_actor(cfg: ApifyConfig, actor_input: dict[str, Any], timeout_s: int = 300, client: httpx.Client | None = None) -> list[dict[str, Any]]:
    """Start the actor, wait for it, return its dataset items (at most max_items, which also caps the spend)."""
    actor = cfg.actor.strip().replace("/", "~")
    url = f"{API}/acts/{actor}/run-sync-get-dataset-items"
    params = {"maxItems": cfg.max_items, "timeout": timeout_s, "format": "json", "clean": "true"}
    c = client or httpx.Client(timeout=timeout_s + 30)
    try:
        r = c.post(url, params=params, json=actor_input, headers={"Authorization": f"Bearer {cfg.token}"})
    except httpx.HTTPError as exc:
        raise ApifyError(f"Apify not reachable: {exc}") from exc
    finally:
        if client is None:
            c.close()
    if r.status_code == 401:
        raise ApifyError("Apify rejected the token (401) — check Settings → Integrations")
    if r.status_code == 404:
        raise ApifyError(f"Apify actor '{cfg.actor}' not found (404)")
    if r.status_code == 408:
        raise ApifyError("Apify actor run timed out")
    if r.status_code >= 400:
        raise ApifyError(f"Apify returned HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    if not isinstance(data, list):
        raise ApifyError("Apify returned something other than a list of items")
    return [d for d in data[: cfg.max_items] if isinstance(d, dict)]


def _pick(item: dict[str, Any], *keys: str) -> Any:
    lower = {k.lower(): v for k, v in item.items()}
    for k in keys:
        v = item.get(k, lower.get(k.lower()))
        if isinstance(v, list):
            v = v[0] if v else None
        if v not in (None, ""):
            return v
    return None


def _date(v: Any) -> datetime | None:
    if v in (None, ""):
        return None
    s = str(v).strip()
    d = gem_datetime(s)
    if d:
        return d
    for fmt in ("%d-%m-%Y %I:%M %p", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def item_to_bid(item: dict[str, Any]) -> GemBid | None:
    """Map one Apify item to a GemBid, or None if it has no GeM bid number."""
    if "b_bid_number" in item:
        try:
            return bid_from_doc(item)
        except Exception:  # noqa: BLE001
            return None
    number = _pick(item, "bidNumber", "bid_number", "bidNo", "bid_no", "number", "ref_no", "referenceNumber")
    if not number:
        m = BID_NO.search(json.dumps(item, default=str))
        number = m.group(0) if m else None
    if not number or not BID_NO.fullmatch(str(number).strip()):
        return None
    number = str(number).strip().upper()
    url = str(_pick(item, "url", "bidUrl", "documentUrl", "link", "detailUrl") or "")
    m = DOC_ID.search(url)
    b_id = str(_pick(item, "b_id", "bidId", "id") or (m.group(1) if m else ""))
    if not b_id.isdigit():
        b_id = number  # no portal id: the ingest step matches on the bid number instead
    title = str(_pick(item, "title", "items", "item", "itemName", "category", "description") or number)
    kind = "ra" if "/R/" in number else "bid"
    return GemBid(
        b_id=b_id, bid_number=number, title=title[:2000],
        description=str(_pick(item, "description", "details")) if _pick(item, "description", "details") not in (None, title) else None,
        category="services" if "service" in title.lower() else "goods",
        quantity=int(q) if str(q := _pick(item, "quantity", "qty") or "").isdigit() else None,
        ministry=_pick(item, "ministry", "ministryName"), department=_pick(item, "department", "departmentName", "organisation", "organization"),
        bid_start_at=_date(_pick(item, "startDate", "start_date", "bidStartDate", "publishedAt", "published_at")),
        bid_end_at=_date(_pick(item, "endDate", "end_date", "bidEndDate", "closingDate", "deadline", "bid_end_at")),
        cancelled=str(_pick(item, "status") or "").lower() == "cancelled",
        tender_type="open", rate_contract=False, kind=kind,
        parent_bid_number=_pick(item, "parentBidNumber", "parent_bid_number"),
        buyer_status=0, single_packet=False, has_schedules=False,
    )
