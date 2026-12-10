"""AI extraction (Phase 3, step 2): key terms from the tender's document text, each with the page it came from.

Provider: OpenAI Chat Completions with a strict JSON schema (plain HTTPS, no SDK). Rules (plan §7.4):
- never invent: the model must answer null when a value is not in the text, and cite the page marker for every value;
- amounts are checked against the cited page (₹ 25,000 / 2.5 lakh / 1.2 crore); an amount not found there is kept but
  marked "unconfirmed" and lowers the confidence;
- a user-verified extraction is never overwritten; values read from a portal's structured data (GeM bid document, NIC
  details) are kept and only gaps are filled;
- every call is logged in ai_call with its cost; the monthly budget (Settings → Integrations) is checked before a call.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import AiCall, DocumentPage, ExtractedFields, Tender, TenderDocument
from app.services import settings_store

API_URL = "https://api.openai.com/v1/chat/completions"
MAX_CHARS = 80_000  # ≈ 20k tokens of document text per tender
OUT_TOKENS_ESTIMATE = 2_500
# USD per 1M tokens (input, output). Unknown models: set the prices in Settings → Integrations.
PRICES = {
    "gpt-4.1-mini": (0.40, 1.60), "gpt-4.1-nano": (0.10, 0.40), "gpt-4.1": (2.00, 8.00),
    "gpt-4o-mini": (0.15, 0.60), "gpt-4o": (2.50, 10.00),
}
DEFAULT_PRICE = (2.00, 8.00)  # unknown model and no override: assume an expensive one so the budget errs on the safe side
KIND_ORDER = {"nit": 0, "bid_doc": 1, "boq": 2, "other": 3, "corrigendum": 4}
STRUCTURED_MODELS = ("gem-bid-document", "gepnic-portal")
HINTS = re.compile(r"emd|earnest|turnover|experience|eligib|qualif|validity|performance\s+(security|guarantee|bank)|warrant|"
                   r"payment|deliver|completion|schedule|date|time|boq|quantit|make\s+in\s+india|msme|mse|oem|authori[sz]ation|"
                   r"tender\s+fee|document\s+fee|cost\s+of\s+tender|estimated|value", re.I)


class AiError(RuntimeError):
    def __init__(self, message: str, code: str = "ai_error", status: int = 502) -> None:
        super().__init__(message)
        self.code, self.status = code, status


# ------------------------------------------------------------------ settings / budget


@dataclass
class AiConfig:
    api_key: str | None
    model: str
    budget_inr: float
    auto: bool
    price_in: float
    price_out: float
    usd_inr: float

    def cost_inr(self, tokens_in: int, tokens_out: int) -> float:
        return round((tokens_in * self.price_in + tokens_out * self.price_out) / 1_000_000 * self.usd_inr, 4)


def config(db: Session, org_id: uuid.UUID) -> AiConfig:
    raw = settings_store.get_raw(db, org_id, "integrations")
    model = (raw.get("openai_model") or "gpt-4.1-mini").strip()
    base = PRICES.get(model) or next((v for k, v in PRICES.items() if model.startswith(k + "-")), DEFAULT_PRICE)

    def num(key: str, default: float) -> float:
        try:
            v = raw.get(key)
            return float(v) if v not in (None, "") else default
        except (TypeError, ValueError):
            return default

    return AiConfig(
        api_key=settings_store.get_secret(db, org_id, "integrations", "openai_api_key"), model=model,
        budget_inr=num("ai_monthly_budget_inr", 1000), auto=bool(raw.get("ai_auto_extract", True)),
        price_in=num("ai_price_in_usd_per_m", base[0]), price_out=num("ai_price_out_usd_per_m", base[1]), usd_inr=num("usd_inr", 88),
    )


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(IST)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_this_month(db: Session, org_id: uuid.UUID) -> tuple[float, int]:
    row = db.execute(select(func.coalesce(func.sum(AiCall.cost_inr), 0.0), func.count(AiCall.id))
                     .where(AiCall.org_id == org_id, AiCall.created_at >= month_start())).one()
    return float(row[0]), int(row[1])


# ------------------------------------------------------------------ document text → prompt


@dataclass
class PageRef:
    marker: int
    document_id: uuid.UUID
    document: str
    page: int
    text: str


def collect_pages(db: Session, tender: Tender, max_chars: int = MAX_CHARS) -> list[PageRef]:
    """Pages of the tender's read documents (NIT first). Long tenders: the first pages of each document plus the pages
    that mention eligibility, money, dates or quantities, in document order, up to max_chars."""
    docs = sorted((d for d in tender.documents if d.text_status == "done"), key=lambda d: (KIND_ORDER.get(d.kind, 5), d.created_at))
    pages: list[PageRef] = []
    for d in docs:
        for p in db.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id).order_by(DocumentPage.page_no)):
            if p.text.strip():
                pages.append(PageRef(0, d.id, d.name, p.page_no, p.text))
    if sum(len(p.text) for p in pages) > max_chars:
        def score(p: PageRef) -> float:
            return (100 if p.page <= 3 else 0) + len(HINTS.findall(p.text))

        keep: set[int] = set()
        total = 0
        for i in sorted(range(len(pages)), key=lambda i: -score(pages[i])):
            if total + len(pages[i].text) > max_chars:
                continue
            keep.add(i)
            total += len(pages[i].text)
        pages = [p for i, p in enumerate(pages) if i in keep]
    for i, p in enumerate(pages, 1):
        p.marker = i
    return pages


SYSTEM = """You read Indian government tender documents and return key terms as JSON.
Rules:
- Use ONLY the document text given. If a value is not stated, return null. Never guess or use typical values.
- Every value has "ref": the number of the [P<n>] marker of the page where it is stated (null when value is null).
- Amounts in Indian rupees as plain numbers: "Rs. 2.5 Lakh" = 250000, "1.2 Crore" = 12000000, "₹ 25,000/-" = 25000.
- emd: earnest money deposit / bid security amount. tender_value: estimated cost / value of the work or supply.
- turnover_req: minimum average annual turnover required from the bidder (rupees). experience_req: the past-experience
  requirement in one sentence. oem_required: true if an OEM authorisation / manufacturer certificate is required.
- msme_exemption: true if MSEs/MSMEs are exempted from EMD or tender fee, false if the document says no exemption.
- make_in_india_clause: true if a Make in India / local content / Class-I local supplier clause applies.
- Dates as "YYYY-MM-DD HH:MM" in Indian time (24-hour); when only a date is given use 00:00, or 23:59 for a last date.
- boq_items: the main items with quantity and unit (at most 40). eligibility_summary: 1–3 plain sentences on who can bid.
- pq_criteria: every pre-qualification / eligibility condition a bidder must meet (at most 25), one per entry:
  "text" = the condition in one short sentence; "category" = turnover | net_worth | experience_years | similar_work |
  certification | registration | oem | msme | local_content | other; "amount" = rupees the condition names (turnover,
  net worth, or the value of ONE similar order), "years" = the period it looks back on (e.g. last 3 years) or the years
  of experience required, "count" = number of similar orders required, "item" = the certificate / registration /
  OEM / product named. Use null for parts not stated.
- confidence: 0 to 1, how sure you are overall."""


def _field(kind: str) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": ["value", "ref"],
            "properties": {"value": {"type": [kind, "null"]}, "ref": {"type": ["integer", "null"]}}}


AMOUNT_FIELDS = ("emd", "tender_value", "turnover_req", "doc_fee")
PQ_CATEGORIES = ("turnover", "net_worth", "experience_years", "similar_work", "certification", "registration", "oem", "msme",
                 "local_content", "other")
FIELDS: dict[str, str] = {
    "emd": "number", "tender_value": "number", "turnover_req": "number", "doc_fee": "number",
    "experience_req": "string", "oem_required": "boolean", "msme_exemption": "boolean", "make_in_india_clause": "boolean",
    "bid_validity_days": "integer", "performance_security_pct": "number",
    "bid_end_at": "string", "bid_open_at": "string", "prebid_at": "string",
    "warranty": "string", "payment_terms": "string", "delivery_period": "string", "location": "string",
}
SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False,
    "required": [*FIELDS, "boq_items", "pq_criteria", "eligibility_summary", "confidence"],
    "properties": {
        **{k: _field(t) for k, t in FIELDS.items()},
        "boq_items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["item", "qty", "unit", "ref"],
            "properties": {"item": {"type": "string"}, "qty": {"type": ["number", "null"]}, "unit": {"type": ["string", "null"]},
                           "ref": {"type": ["integer", "null"]}}}},
        "pq_criteria": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "category", "amount", "years", "count", "item", "ref"],
            "properties": {"text": {"type": "string"}, "category": {"type": "string", "enum": list(PQ_CATEGORIES)},
                           "amount": {"type": ["number", "null"]}, "years": {"type": ["number", "null"]},
                           "count": {"type": ["integer", "null"]}, "item": {"type": ["string", "null"]},
                           "ref": {"type": ["integer", "null"]}}}},
        "eligibility_summary": {"type": ["string", "null"]},
        "confidence": {"type": "number"},
    },
}


def build_messages(tender: Tender, pages: list[PageRef]) -> list[dict[str, str]]:
    head = f"Tender: {tender.title}\nReference: {tender.ref_no or '-'}\nBuyer: {tender.buyer.name if tender.buyer else '-'}\n"
    body = "\n\n".join(f"[P{p.marker}] (document: {p.document}, page {p.page})\n{p.text}" for p in pages)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": head + "\n" + body}]


# ------------------------------------------------------------------ calling the model


def call_openai(cfg: AiConfig, messages: list[dict[str, str]], client: httpx.Client | None = None,
                schema: dict[str, Any] | None = None, name: str = "tender_terms") -> tuple[dict[str, Any], int, int]:
    body = {"model": cfg.model, "messages": messages,
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema or SCHEMA}}}
    own = client is None
    http = client or httpx.Client(timeout=httpx.Timeout(150, connect=15))
    try:
        r = http.post(API_URL, json=body, headers={"Authorization": f"Bearer {cfg.api_key}"})
    except httpx.HTTPError as exc:
        raise AiError(f"Could not reach OpenAI ({exc.__class__.__name__})", "ai_unreachable") from exc
    finally:
        if own:
            http.close()
    if r.status_code == 401:
        raise AiError("OpenAI rejected the API key. Check it in Settings → Integrations.", "ai_bad_key", 400)
    if r.status_code == 404:
        raise AiError(f"OpenAI does not offer the model '{cfg.model}' to this key. Change it in Settings → Integrations.", "ai_bad_model", 400)
    if r.status_code == 429:
        raise AiError("OpenAI says: rate limit or no credit left on the account. Try later or add credit.", "ai_rate_limited", 429)
    if r.status_code != 200:
        msg = ""
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            pass
        raise AiError(f"OpenAI error HTTP {r.status_code}: {msg[:200]}", "ai_error")
    data = r.json()
    usage = data.get("usage") or {}
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    if msg.get("refusal"):
        raise AiError(f"The model declined: {msg['refusal'][:200]}", "ai_refused")
    try:
        parsed = json.loads(msg.get("content") or "")
    except ValueError as exc:
        raise AiError("The model's answer was not valid JSON", "ai_bad_answer") from exc
    return parsed, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


# ------------------------------------------------------------------ checking + applying the answer


_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|lac|crores?|cr\.?|million)?", re.I)


def amounts_in(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    for m in _NUM.finditer(text):
        try:
            n = Decimal(m.group(1).replace(",", ""))
        except InvalidOperation:
            continue
        unit = (m.group(2) or "").lower()
        out.add(n)
        if unit.startswith(("lakh", "lac")):
            out.add(n * 100_000)
        elif unit.startswith("cr"):
            out.add(n * 10_000_000)
        elif unit == "million":
            out.add(n * 1_000_000)
    return out


def _date(v: Any) -> datetime | None:
    if not isinstance(v, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(v.strip()[:16], fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


@dataclass
class Extraction:
    values: dict[str, Any]
    refs: dict[str, PageRef]
    unconfirmed: list[str]
    boq: list[dict[str, Any]]
    summary: str | None
    confidence: float
    pq: list[dict[str, Any]] | None = None


def check(answer: dict[str, Any], pages: list[PageRef]) -> Extraction:
    by_marker = {p.marker: p for p in pages}
    values: dict[str, Any] = {}
    refs: dict[str, PageRef] = {}
    unconfirmed: list[str] = []
    for k, kind in FIELDS.items():
        f = answer.get(k) or {}
        v, ref = f.get("value"), f.get("ref")
        if v is None or v == "":
            continue
        page = by_marker.get(ref) if isinstance(ref, int) else None
        if kind == "number":
            try:
                v = Decimal(str(v))
            except InvalidOperation:
                continue
            if v < 0:
                continue
            if k in AMOUNT_FIELDS and (page is None or not any(abs(a - v) <= 1 for a in amounts_in(page.text))):
                unconfirmed.append(k)
        elif kind == "integer":
            if not isinstance(v, int) or v < 0 or v > 3650:
                continue
        elif kind == "string" and k.endswith("_at"):
            v = _date(v)
            if v is None:
                continue
        elif kind == "string":
            v = str(v).strip()[:1000]
        if k == "performance_security_pct" and not (0 <= v <= 100):
            continue
        values[k] = v
        if page is not None:
            refs[k] = page
        elif k not in unconfirmed:
            unconfirmed.append(k)
    boq = []
    for it in (answer.get("boq_items") or [])[:40]:
        name = str(it.get("item") or "").strip()
        if not name:
            continue
        page = by_marker.get(it.get("ref")) if isinstance(it.get("ref"), int) else None
        boq.append({"item": name[:300], "qty": it.get("qty"), "unit": (it.get("unit") or "")[:30] or None,
                    "page": page.page if page else None, "document_id": str(page.document_id) if page else None})
    pq = []
    for c in (answer.get("pq_criteria") or [])[:25]:
        text = str(c.get("text") or "").strip()
        if not text:
            continue
        page = by_marker.get(c.get("ref")) if isinstance(c.get("ref"), int) else None
        amount = c.get("amount")
        amount_ok = amount is None or (page is not None and any(abs(a - Decimal(str(amount))) <= 1 for a in amounts_in(page.text)))
        pq.append({"text": text[:500], "category": c.get("category") if c.get("category") in PQ_CATEGORIES else "other",
                   "amount": float(amount) if isinstance(amount, (int, float)) and amount >= 0 else None,
                   "years": float(c["years"]) if isinstance(c.get("years"), (int, float)) and 0 < c["years"] <= 50 else None,
                   "count": c.get("count") if isinstance(c.get("count"), int) and 0 < c["count"] <= 50 else None,
                   "item": (str(c.get("item")).strip()[:200] or None) if c.get("item") else None,
                   "page": page.page if page else None, "document": page.document if page else None, "unconfirmed": not amount_ok})
    try:
        conf = max(0.0, min(1.0, float(answer.get("confidence") or 0)))
    except (TypeError, ValueError):
        conf = 0.0
    if values:
        conf *= 1 - 0.5 * len(unconfirmed) / max(1, len(values))
    summary = (answer.get("eligibility_summary") or "").strip()[:2000] or None
    return Extraction(values, refs, unconfirmed, boq, summary, round(conf, 3), pq)


EF_FIELDS = {"emd": "emd", "tender_value": "tender_value", "turnover_req": "turnover_req", "experience_req": "experience_req",
             "oem_required": "oem_required", "msme_exemption": "msme_exemption", "make_in_india_clause": "make_in_india_clause",
             "bid_validity_days": "bid_validity_days", "performance_security_pct": "performance_security_pct"}
CLAUSE_FIELDS = ("warranty", "payment_terms", "delivery_period", "doc_fee", "location")
TENDER_FILL = {"emd": "emd_amount", "tender_value": "tender_value", "doc_fee": "doc_fee", "bid_end_at": "bid_end_at",
               "bid_open_at": "bid_open_at", "prebid_at": "prebid_at", "location": "location"}


def apply(db: Session, t: Tender, x: Extraction, model: str) -> ExtractedFields:
    ef = db.scalar(select(ExtractedFields).where(ExtractedFields.tender_id == t.id))
    if ef is None:
        ef = ExtractedFields(org_id=t.org_id, tender_id=t.id, is_demo=t.is_demo, boq_items=[], key_dates={}, page_refs={}, clauses={})
        db.add(ef)
    keep_structured = (ef.model or "").split("+")[0] in STRUCTURED_MODELS
    for k, col in EF_FIELDS.items():
        if k in x.values and not (keep_structured and getattr(ef, col) is not None):
            v = x.values[k]
            setattr(ef, col, float(v) if k == "performance_security_pct" else v)
    dates = dict(ef.key_dates or {})
    for k in ("bid_end_at", "bid_open_at", "prebid_at"):
        if k in x.values and not (keep_structured and dates.get(k)):
            dates[k] = x.values[k].isoformat()
    ef.key_dates = dates
    refs = {k: v for k, v in (ef.page_refs or {}).items() if not keep_structured or k not in x.refs}
    refs.update({k: p.page for k, p in x.refs.items()})
    ef.page_refs = refs
    clauses = dict(ef.clauses or {})
    for k in CLAUSE_FIELDS:
        if k in x.values:
            clauses[k] = str(x.values[k]) if isinstance(x.values[k], Decimal) else x.values[k]
    clauses["sources"] = {k: {"document_id": str(p.document_id), "document": p.document, "page": p.page} for k, p in x.refs.items()}
    clauses["unconfirmed"] = x.unconfirmed
    if x.pq is not None:
        clauses["pq"] = x.pq
    clauses["extracted_at"] = datetime.now(IST).isoformat()
    ef.clauses = clauses
    if x.boq and not (keep_structured and ef.boq_items):
        ef.boq_items = x.boq
    if x.summary and not (keep_structured and ef.eligibility_summary):
        ef.eligibility_summary = x.summary
    ef.confidence = x.confidence if not keep_structured else max(ef.confidence or 0, x.confidence)
    ef.model = f"{ef.model.split('+')[0]}+openai:{model}" if keep_structured else f"openai:{model}"
    ef.updated_at = datetime.now(IST)
    for k, col in TENDER_FILL.items():  # fill gaps on the tender itself; portal values always win
        if k in x.values and getattr(t, col) is None and k not in x.unconfirmed:
            v = x.values[k]
            setattr(t, col, v[:300] if isinstance(v, str) else v)
    db.flush()
    return ef


# ------------------------------------------------------------------ entry point


def extract_tender(db: Session, tender: Tender, user_id: uuid.UUID | None = None, client: httpx.Client | None = None,
                   force: bool = False) -> ExtractedFields:
    cfg = config(db, tender.org_id)
    if not cfg.api_key:
        raise AiError("AI extraction is not set up: add an OpenAI API key in Settings → Integrations.", "ai_not_configured", 503)
    existing = db.scalar(select(ExtractedFields).where(ExtractedFields.tender_id == tender.id))
    if existing is not None and existing.verified_at is not None and not force:
        raise AiError("This extraction was verified by a user; it is not overwritten.", "verified", 409)
    pages = collect_pages(db, tender)
    if not pages:
        raise AiError("No document text yet. Upload the tender PDF in the Documents tab (or wait until it has been read).",
                      "no_document_text", 409)
    messages = build_messages(tender, pages)
    est = cfg.cost_inr(sum(len(m["content"]) for m in messages) // 3, OUT_TOKENS_ESTIMATE)
    spent, _ = spent_this_month(db, tender.org_id)
    if cfg.budget_inr <= 0 or spent + est > cfg.budget_inr:
        raise AiError(f"Monthly AI budget reached (₹{spent:,.0f} of ₹{cfg.budget_inr:,.0f} used). Raise it in Settings → Integrations.",
                      "ai_budget_reached", 402)
    call = AiCall(org_id=tender.org_id, tender_id=tender.id, user_id=user_id, purpose="extract", model=cfg.model, is_demo=False)
    try:
        answer, tin, tout = call_openai(cfg, messages, client)
    except AiError as exc:
        call.ok, call.error = False, str(exc)[:300]
        db.add(call)
        db.commit()
        raise
    call.tokens_in, call.tokens_out, call.cost_inr = tin, tout, cfg.cost_inr(tin, tout)
    db.add(call)
    ef = apply(db, tender, check(answer, pages), cfg.model)
    db.commit()
    return ef


def pending_query(org_id: uuid.UUID | None = None) -> Any:
    """Open, relevant, real tenders with read document text and no AI extraction yet (and no failed try in 24 h)."""
    from datetime import timedelta

    has_text = select(TenderDocument.id).where(TenderDocument.tender_id == Tender.id, TenderDocument.text_status == "done").exists()
    ai_done = select(ExtractedFields.id).where(ExtractedFields.tender_id == Tender.id,
                                               (ExtractedFields.model.like("%openai:%")) | ExtractedFields.verified_at.is_not(None)).exists()
    tried = select(AiCall.id).where(AiCall.tender_id == Tender.id, AiCall.created_at > datetime.now(IST) - timedelta(hours=24)).exists()
    q = (select(Tender).where(Tender.is_demo.is_(False), Tender.status == "open", Tender.relevance_score > 0, has_text, ~ai_done, ~tried,
                              Tender.ai_relevant.is_not(False))
         .order_by(Tender.relevance_score.desc(), Tender.bid_end_at))
    return q.where(Tender.org_id == org_id) if org_id else q


def extract_pending(db: Session, limit: int = 20, client: httpx.Client | None = None) -> dict[str, int]:
    stats = {"extracted": 0, "failed": 0, "skipped": 0}
    for t in db.scalars(pending_query().limit(limit)).all():
        cfg = config(db, t.org_id)
        if not cfg.api_key or not cfg.auto:
            stats["skipped"] += 1
            continue
        try:
            extract_tender(db, t, client=client)
            stats["extracted"] += 1
        except AiError as exc:
            db.rollback()
            stats["failed"] += 1
            if exc.code in ("ai_budget_reached", "ai_bad_key", "ai_bad_model", "ai_rate_limited"):
                break  # same answer for every tender: stop this run
    return stats
