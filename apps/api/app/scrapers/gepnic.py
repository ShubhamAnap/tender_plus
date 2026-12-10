"""State NIC e-procurement portals (GePNIC, new generation) — Phase 2.

UP, Jharkhand, MP, Maharashtra, Rajasthan … run the same NIC software. Its public site is a single-page app
backed by a JSON service (`/nggepnic_home_service`). We use only the calls the public pages make without a
CAPTCHA:

- POST /activesearch/get-org-list-active          → organisations with active tenders (dropdown)
- POST /home/front-end-latest-active-tenders-orgwise {org, offset, limit≤50, isCountRequest}
                                                   → that organisation's active tenders (dates, IDs)
- POST /home/tender-details {workItemId}           → full details (EMD, fee, value, location, documents …)

Searches, "Tenders by organisation" counts and results (Tender Status) need a CAPTCHA on these portals and are
never automated. ≤1 request/second per portal.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.core.config import IST
from app.services.crawl_guard import CrawlBlocked
from app.services.india import canonical_state, state_from_pin, state_in_text

SERVICE = "/nggepnic_home_service"
PAGE_SIZE = 50  # the portal rejects larger pages
USER_AGENT = "Mozilla/5.0 (compatible; TenderPulse/1.0; tender alerts)"


class GepnicError(RuntimeError):
    pass


class GepnicClient:
    def __init__(self, base_url: str, min_interval: float = 1.0, client: httpx.Client | None = None) -> None:
        self.base = base_url.rstrip("/")
        self.api = self.base + SERVICE
        self.min_interval = min_interval
        self.requests = 0
        self.on_request: Any = None  # crawl guard: daily cap + Stop button
        self._last = 0.0
        self._own = client is None
        self.http = client or httpx.Client(
            timeout=60, follow_redirects=True, verify=False,  # several NIC portals send incomplete certificate chains
            headers={"User-Agent": USER_AGENT, "Referer": self.base + "/", "Accept": "application/json"},
        )

    def __enter__(self) -> GepnicClient:
        return self

    def __exit__(self, *exc: object) -> None:
        if self._own:
            self.http.close()

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        if self.on_request:
            self.on_request()

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(3):
            self._throttle()
            self.requests += 1
            try:
                r = self.http.post(self.api + path, json=body)
            except httpx.HTTPError as exc:
                last = exc
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 429 or (r.status_code == 403 and attempt == 2):
                raise CrawlBlocked(f"{self.base} answered HTTP {r.status_code}")
            if r.status_code == 200:
                if not r.content.strip():
                    return {}  # the portal answers an empty body when there is nothing to list
                try:
                    data = r.json()
                except ValueError as exc:
                    raise GepnicError(f"{path}: not JSON") from exc
                return data if isinstance(data, dict) else {"items": data}
            if r.status_code in (400, 404) or "Validation" in r.text:
                raise GepnicError(f"{path}: HTTP {r.status_code} {r.text[:120]}")
            last = GepnicError(f"{path}: HTTP {r.status_code}")
            time.sleep(2 * (attempt + 1))
        raise GepnicError(f"{self.base} not reachable: {last}")

    def organisations(self) -> list[str]:
        data = self.post("/activesearch/get-org-list-active", {})
        return [str(o.get("stringValue") or "").strip() for o in data.get("dropdownList") or [] if o.get("stringValue")]

    def latest(self, org: str, offset: int = 0) -> tuple[int | None, list[dict[str, Any]]]:
        data = self.post("/home/front-end-latest-active-tenders-orgwise",
                         {"limit": PAGE_SIZE, "offset": offset, "isCountRequest": offset == 0, "org": org})
        return data.get("tendersCount"), list(data.get("frontEndLatestActiveTendersList") or [])

    def details(self, work_item_id: str) -> dict[str, Any]:
        return self.post("/home/tender-details", {"workItemId": work_item_id})

    def tender_url(self, work_item_id: str) -> str:
        return f"{self.base}/#/FrontEndTenderDetailsExternal?tnid={work_item_id}"


# ------------------------------------------------------------------ parsing


def nic_datetime(s: Any) -> datetime | None:
    """'07-Dec-2026 04:00 PM' (IST) → aware datetime; 'NA' / None → None."""
    if not s or not isinstance(s, str):
        return None
    s = re.sub(r"\s+", " ", s.strip())
    for fmt in ("%d-%b-%Y %I:%M %p", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def money(s: Any) -> Decimal | None:
    if s is None:
        return None
    if isinstance(s, (int, float, Decimal)):
        return Decimal(str(s))
    t = str(s).replace(",", "").replace("₹", "").strip()
    if not t or t.upper() in ("NA", "N/A", "NIL", "-"):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _clean(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _na(s: Any) -> str | None:
    v = _clean(s)
    return None if not v or v.upper() in ("NA", "N/A", "NIL", "NONE", "-") else v


@dataclass
class NicTender:
    tender_id: str  # e.g. 2026_DVVNL_1189526_2 — the ID bidders search for on the portal
    ref_no: str | None
    title: str
    org: str
    work_item_id: str
    published_at: datetime | None
    bid_end_at: datetime | None
    bid_open_at: datetime | None

    @property
    def informative(self) -> bool:
        """False when the title is only a reference number ('EDCA-23/2026-27', 'Work') — then we read the details."""
        words = re.findall(r"[A-Za-z]{3,}", self.title)
        return len(words) >= 2


def row_to_tender(row: dict[str, Any]) -> NicTender | None:
    tid = _clean(row.get("tenderId"))
    if not tid or not row.get("workItemId"):
        return None
    return NicTender(
        tender_id=tid, ref_no=_na(row.get("tenderRefNo")), title=_clean(row.get("tenderTitle")) or tid,
        org=_clean(row.get("orgDept")), work_item_id=str(row["workItemId"]),
        published_at=nic_datetime(row.get("publishDate")), bid_end_at=nic_datetime(row.get("closingDate")),
        bid_open_at=nic_datetime(row.get("openingDate")),
    )


CATEGORY = {"works": "works", "goods": "goods", "services": "services", "service": "services"}
TENDER_TYPE = {"open tender": "open", "limited": "limited", "limited tender": "limited", "global tenders": "global", "global tender": "global"}


@dataclass
class NicDetails:
    org_chain: str | None = None
    description: str | None = None
    category: str | None = None
    tender_type: str | None = None
    product_category: str | None = None
    tender_value: Decimal | None = None
    emd_amount: Decimal | None = None
    emd_exempt: bool = False
    doc_fee: Decimal | None = None
    published_at: datetime | None = None
    bid_end_at: datetime | None = None
    bid_open_at: datetime | None = None
    prebid_at: datetime | None = None
    location: str | None = None
    pincode: str | None = None
    state: str | None = None
    bid_validity_days: int | None = None
    period_of_work_days: int | None = None
    pre_qualification: str | None = None
    documents: list[dict[str, Any]] = field(default_factory=list)
    corrigenda: list[dict[str, Any]] = field(default_factory=list)


def parse_details(data: dict[str, Any], portal_state: str | None = None) -> NicDetails:
    td = data.get("tenderDetails") or {}
    oi = data.get("tenderOtherInfo") or {}
    basic = oi.get("tenderBasicDetails") or {}
    work = oi.get("tenderWorkItemDetails") or {}
    dates = oi.get("tenderCriticalDates") or {}
    fee = oi.get("tenderFeeDetails") or {}
    emd = oi.get("emdfeeDetails") or {}
    pin = str(work.get("pincode") or "").strip() or None
    location = _na(work.get("location"))
    state = state_from_pin(pin) or state_in_text(location) or canonical_state(portal_state)
    docs = []
    for kind, key in (("nit", "nitDocuments"), ("boq", "workItemDocuments")):
        for d in oi.get(key) or []:
            name = _clean(d.get("documentName"))
            if name:
                k = kind if kind == "nit" else ("boq" if (d.get("documentType") or "").upper() == "BOQ" else "other")
                docs.append({"name": name[:300], "kind": k, "description": _na(d.get("description")),
                             "size_kb": d.get("docSize")})
    corr = []
    for c in oi.get("tenderCorrigendums") or []:
        if isinstance(c, dict):
            corr.append({"title": _clean(c.get("corrigendumTitle") or c.get("title") or c.get("description") or "Corrigendum"),
                         "published_at": nic_datetime(c.get("publishedDate") or c.get("publishDate") or c.get("corrigendumPublishedDate")),
                         "type": _na(c.get("corrigendumType") or c.get("type"))})

    def _int(v: Any) -> int | None:
        try:
            return int(str(v).strip())
        except (TypeError, ValueError):
            return None

    return NicDetails(
        org_chain=_na(td.get("orgChain")),
        description=_na(work.get("workDescription")),
        category=CATEGORY.get(_clean(basic.get("tenderCategory")).lower()),
        tender_type=TENDER_TYPE.get(_clean(basic.get("tenderType")).lower()),
        product_category=_na(work.get("productCategory")),
        tender_value=money(work.get("tenderValue")),
        emd_amount=money(emd.get("emdAmount")),
        emd_exempt=_clean(emd.get("emdExemptionAllowed")).lower() == "yes",
        doc_fee=money(fee.get("totalTenderFee") or fee.get("tenderFee")),
        published_at=nic_datetime(dates.get("publishDate") or basic.get("publishDate")),
        bid_end_at=nic_datetime(dates.get("bidSubEndDate")),
        bid_open_at=nic_datetime(dates.get("bidOpeningDate")),
        prebid_at=nic_datetime(dates.get("preBidMeetingDate") or work.get("preBidMeetingDate")),
        location=location, pincode=pin, state=state,
        bid_validity_days=_int(work.get("bidValidity")), period_of_work_days=_int(work.get("periodOfWork")),
        pre_qualification=_na(work.get("preQualDetails")),
        documents=docs, corrigenda=corr,
    )
