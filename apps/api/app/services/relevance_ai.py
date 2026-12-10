"""AI relevance check (Phase 3): a second opinion on tenders the keyword dictionary matched.

Keywords catch "UPS" in "UPS for 200 computers" and in "Supply of 5 kVA online UPS" alike, and miss context such as
"civil works incl. UPS room". The AI reads title + buyer + a short description of up to 25 tenders per request and
answers relevant / not relevant with a 0–100 score and a one-line reason, given what the company sells.

Effects: relevance_score becomes the combined score (relevance.combined_score); tenders marked not relevant are left out
of alert e-mails and are not sent to AI document reading. Nothing is deleted, and a user can override the verdict on the
tender page (that verdict is never replaced by the AI).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models import AiCall, Tender
from app.services import settings_store
from app.services.ai_extract import AiError, call_openai, config, spent_this_month
from app.services.relevance import combined_score

BATCH = 25
MAX_BATCHES_PER_RUN = 4
LOOKBACK = timedelta(days=30)
USER_REASON_PREFIX = "Marked by "

SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["n", "relevant", "score", "reason"],
        "properties": {"n": {"type": "integer"}, "relevant": {"type": "boolean"}, "score": {"type": "integer"},
                       "reason": {"type": "string"}}}}},
}

SYSTEM = """You screen Indian government tenders for a company. Decide for each tender whether the company could bid
as a supplier or contractor for what is being bought.
- relevant = true only if the company's products/services are a main part of the purchase (not a passing mention,
  not an unrelated item that happens to share a word, not a large civil/IT project where they are a minor line).
- score 0–100: 90+ core product, 60–89 clearly relevant, 30–59 partly relevant (one of several items), below 30 not relevant.
- reason: one short sentence (max 20 words) naming the deciding fact.
Answer for every tender number given, using its number as "n"."""


def company_context(db: Session, org_id: uuid.UUID) -> str:
    company = settings_store.get_raw(db, org_id, "company")
    words = settings_store.get_raw(db, org_id, "keywords")
    products = [p.get("term") for p in words.get("products", []) if p.get("term")]
    lines = [f"Company: {company.get('company_name') or 'our company'}"]
    if company.get("product_categories"):
        lines.append("Sells: " + ", ".join(map(str, company["product_categories"])))
    if products:
        lines.append("Products we track: " + ", ".join(products))
    if words.get("negative"):
        lines.append("Not interested in: " + ", ".join(words["negative"]))
    return "\n".join(lines)


def build_messages(context: str, tenders: list[Tender]) -> list[dict[str, str]]:
    rows = []
    for i, t in enumerate(tenders, 1):
        desc = " ".join((t.description or "").split())[:400]
        rows.append(f"#{i} | {t.title[:400]} | buyer: {t.buyer.name if t.buyer else '-'}" + (f" | {desc}" if desc else ""))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": context + "\n\nTenders:\n" + "\n".join(rows)}]


def pending(db: Session, org_id: uuid.UUID, limit: int) -> list[Tender]:
    since = datetime.now(IST) - LOOKBACK
    return list(db.scalars(
        select(Tender).where(Tender.org_id == org_id, Tender.is_demo.is_(False), Tender.status == "open", Tender.relevance_score > 0,
                             Tender.ai_checked_at.is_(None), Tender.created_at >= since)
        .order_by(Tender.created_at.desc()).limit(limit)
    ).unique())


def check_batch(db: Session, tenders: list[Tender], client: httpx.Client | None = None) -> int:
    """One AI request for up to BATCH tenders. Returns how many got a verdict."""
    if not tenders:
        return 0
    org_id = tenders[0].org_id
    cfg = config(db, org_id)
    if not cfg.api_key:
        raise AiError("No OpenAI key", "ai_not_configured", 503)
    messages = build_messages(company_context(db, org_id), tenders)
    est = cfg.cost_inr(sum(len(m["content"]) for m in messages) // 3, 60 * len(tenders))
    spent, _ = spent_this_month(db, org_id)
    if cfg.budget_inr <= 0 or spent + est > cfg.budget_inr:
        raise AiError("Monthly AI budget reached", "ai_budget_reached", 402)
    call = AiCall(org_id=org_id, purpose="relevance", model=cfg.model, is_demo=False)
    try:
        answer, tin, tout = call_openai(cfg, messages, client, schema=SCHEMA, name="tender_relevance")
    except AiError as exc:
        call.ok, call.error = False, str(exc)[:300]
        db.add(call)
        db.commit()
        raise
    call.tokens_in, call.tokens_out, call.cost_inr = tin, tout, cfg.cost_inr(tin, tout)
    db.add(call)
    now = datetime.now(IST)
    done = 0
    for item in answer.get("items") or []:
        n = item.get("n")
        if not isinstance(n, int) or not 1 <= n <= len(tenders):
            continue
        t = tenders[n - 1]
        if t.ai_reason and t.ai_reason.startswith(USER_REASON_PREFIX):
            continue  # a user's verdict wins
        score = max(0, min(100, int(item.get("score") or 0)))
        relevant = bool(item.get("relevant")) and score >= 30
        t.ai_relevant, t.ai_score, t.ai_reason, t.ai_checked_at = relevant, score, str(item.get("reason") or "")[:300] or None, now
        t.relevance_score = combined_score(t.keyword_score if t.keyword_score is not None else t.relevance_score, relevant, score)
        done += 1
    db.commit()
    return done


def check_pending(db: Session, client: httpx.Client | None = None) -> dict[str, int]:
    """Beat job: AI verdicts for newly stored keyword matches (per organisation with a key and the check switched on)."""
    stats = {"checked": 0, "batches": 0, "failed": 0}
    orgs = db.scalars(select(Tender.org_id).where(Tender.is_demo.is_(False), Tender.ai_checked_at.is_(None)).distinct()).all()
    for org_id in orgs:
        raw = settings_store.get_raw(db, org_id, "integrations")
        if not raw.get("ai_relevance_check", True) or not config(db, org_id).api_key:
            continue
        for _ in range(MAX_BATCHES_PER_RUN):
            batch = pending(db, org_id, BATCH)
            if not batch:
                break
            try:
                stats["checked"] += check_batch(db, batch, client)
                stats["batches"] += 1
            except AiError:
                db.rollback()
                stats["failed"] += 1
                break
    return stats


def set_by_user(db: Session, t: Tender, relevant: bool, user_name: str) -> Tender:
    now = datetime.now(IST)
    t.ai_relevant, t.ai_score, t.ai_checked_at = relevant, (85 if relevant else 0), now
    t.ai_reason = f"{USER_REASON_PREFIX}{user_name} on {now:%d %b %Y}"[:300]
    t.relevance_score = combined_score(t.keyword_score if t.keyword_score is not None else t.relevance_score, relevant, t.ai_score)
    db.flush()
    return t
