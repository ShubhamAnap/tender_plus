from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ORM, UserMini

Stage = Literal[
    "identified",
    "reviewing",
    "go",
    "no_go",
    "preparing",
    "submitted",
    "tech_eval",
    "fin_eval",
    "won",
    "lost",
    "cancelled",
]


class PortalMini(ORM):
    id: uuid.UUID
    code: str
    name: str
    family: str
    base_url: str


class BuyerMini(ORM):
    id: uuid.UUID
    name: str
    type: str
    state: str | None = None


class BuyerOut(BuyerMini):
    ministry: str | None = None
    department: str | None = None


class TenderListItem(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    title: str
    buyer: BuyerMini | None
    portal: PortalMini
    category: str
    product_tags: list[str]
    state: str | None
    district: str | None
    tender_value: float | None
    emd_amount: float | None
    emd_exempt_msme: bool
    published_at: datetime | None
    bid_end_at: datetime | None
    status: str
    relevance_score: int
    ai_relevant: bool | None = None
    ai_reason: str | None = None
    corrigenda_count: int = 0
    docs_count: int = 0
    results_count: int = 0
    tracking_id: uuid.UUID | None = None
    tracked_stage: str | None = None
    tender_type: str = "open"
    startup_exempt: bool = False
    surety_bond_allowed: bool = False
    is_favourite: bool = False
    source_url: str
    last_verified_at: datetime | None
    is_demo: bool


class TenderDocumentOut(ORM):
    id: uuid.UUID
    name: str
    kind: str
    url: str
    pages: int | None
    size_bytes: int | None
    text_extracted: bool
    text_status: str  # pending|done|no_file|needs_ocr|failed
    ocr_pages: int = 0
    text_error: str | None = None
    has_file: bool = False
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def _has_file(cls, v: Any) -> Any:
        if hasattr(v, "storage_key"):
            return {**{k: getattr(v, k) for k in ("id", "name", "kind", "url", "pages", "size_bytes", "text_extracted", "text_status",
                                                  "ocr_pages", "text_error", "created_at")},
                    "has_file": bool(v.storage_key) or bool(getattr(v, "is_demo", False))}
        return v


class CorrigendumOut(ORM):
    id: uuid.UUID
    published_at: datetime
    title: str
    changes: list[dict[str, Any]]
    document_id: uuid.UUID | None


class ExtractedOut(ORM):
    id: uuid.UUID
    emd: float | None
    tender_value: float | None
    turnover_req: float | None
    experience_req: str | None
    oem_required: bool | None
    msme_exemption: bool | None
    make_in_india_clause: bool | None
    bid_validity_days: int | None
    performance_security_pct: float | None
    boq_items: list[dict[str, Any]]
    key_dates: dict[str, Any]
    eligibility_summary: str | None
    page_refs: dict[str, Any]
    clauses: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None
    model: str | None
    verified_by_user_id: uuid.UUID | None
    verified_at: datetime | None


class ExtractedUpdate(BaseModel):
    emd: float | None = None
    tender_value: float | None = None
    turnover_req: float | None = None
    experience_req: str | None = None
    oem_required: bool | None = None
    msme_exemption: bool | None = None
    make_in_india_clause: bool | None = None
    bid_validity_days: int | None = None
    performance_security_pct: float | None = None
    boq_items: list[dict[str, Any]] | None = None
    eligibility_summary: str | None = None
    verify: bool = False


class BidderMini(ORM):
    id: uuid.UUID
    name: str
    is_us: bool


class ResultRow(ORM):
    id: uuid.UUID
    rank: int | None
    bidder: BidderMini
    quoted_price: float | None
    technical_status: str
    is_winner: bool
    awarded_value: float | None
    award_date: datetime | None
    source: str
    source_url: str | None
    pct_above_l1: float | None = None


class ChecklistItem(BaseModel):
    key: str
    label: str
    done: bool = False


class TrackingOut(ORM):
    id: uuid.UUID
    tender_id: uuid.UUID
    stage: str
    position: float
    owner: UserMini | None
    our_quote: float | None
    decision_reason: str | None
    notes: str | None
    checklist: list[dict[str, Any]]
    reminders: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TrackingCard(TrackingOut):
    tender: TenderListItem


class ShareIn(BaseModel):
    to: list[str] = Field(min_length=1, max_length=20)
    message: str | None = Field(default=None, max_length=2000)


class AssignIn(BaseModel):
    user_id: uuid.UUID
    note: str | None = Field(default=None, max_length=2000)


class TrackIn(BaseModel):
    stage: Stage = "identified"
    owner_user_id: uuid.UUID | None = None


class TrackingUpdate(BaseModel):
    stage: Stage | None = None
    position: float | None = None
    owner_user_id: uuid.UUID | None = None
    our_quote: float | None = None
    decision_reason: str | None = None
    notes: str | None = None
    checklist: list[ChecklistItem] | None = None
    reminders: dict[str, Any] | None = None


class DuplicateOut(BaseModel):
    id: uuid.UUID
    title: str
    portal: PortalMini
    source_url: str
    reason: str
    similarity: float | None


class NoteOut(ORM):
    id: uuid.UUID
    body: str
    mentions: list[str]
    user: UserMini | None
    created_at: datetime


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class AuditOut(ORM):
    id: uuid.UUID
    action: str
    entity: str | None
    entity_id: str | None
    details: dict[str, Any]
    user: UserMini | None
    ip: str | None
    created_at: datetime


class TenderDetail(TenderListItem):
    portal_tender_id: str
    description: str | None
    buyer_full: BuyerOut | None = None
    doc_fee: float | None
    bid_start_at: datetime | None
    bid_open_at: datetime | None
    prebid_at: datetime | None
    location: str | None
    fetched_at: datetime | None
    content_hash: str | None
    documents: list[TenderDocumentOut]
    corrigenda: list[CorrigendumOut]
    extracted: ExtractedOut | None
    results: list[ResultRow]
    duplicates: list[DuplicateOut]
    tracking: TrackingOut | None
    queue_item_id: uuid.UUID | None = None
    # GeM reverse auction that followed the bid (its result replaces the bid result once published)
    ra_number: str | None = None
    ra_end_at: datetime | None = None
    ra_url: str | None = None


class SimilarTender(BaseModel):
    id: uuid.UUID
    title: str
    buyer: str | None
    published_at: datetime | None
    tender_value: float | None
    status: str
    winner: str | None
    winning_price: float | None
    reason: str


class FacetBucket(BaseModel):
    value: str
    label: str
    count: int


class Facets(BaseModel):
    portal: list[FacetBucket]
    state: list[FacetBucket]
    category: list[FacetBucket]
    status: list[FacetBucket]
    tender_type: list[FacetBucket] = []


class TenderFilters(BaseModel):
    """Filters shared by the explorer, Excel export, saved views and alert previews."""

    q: str | None = None
    exclude: list[str] = Field(default_factory=list)
    match_mode: Literal["any", "all", "phrase", "query"] = "query"
    keywords: list[str] = Field(default_factory=list)
    state: list[str] = Field(default_factory=list)
    district: list[str] = Field(default_factory=list)
    portal: list[str] = Field(default_factory=list)
    buyer: list[str] = Field(default_factory=list)
    category: list[str] = Field(default_factory=list)
    status: list[str] = Field(default_factory=list)
    min_value: float | None = None
    max_value: float | None = None
    min_emd: float | None = None
    max_emd: float | None = None
    msme_exempt: bool | None = None
    deadline_from: date | None = None
    deadline_to: date | None = None
    published_from: date | None = None
    published_to: date | None = None
    relevance_min: int | None = None
    hide_not_relevant: bool | None = None  # leave out tenders the AI check (or a user) marked not relevant
    tracked: bool | None = None
    has_corrigendum: bool | None = None
    has_results: bool | None = None
    min_days_to_deadline: int | None = None
    demo: bool | None = None
    # Addendum A7 / A8
    tab: Literal["all", "fresh", "live", "archive", "favourite"] = "all"
    gem: bool | None = None
    tender_type: list[str] = Field(default_factory=list)
    startup_exempt: bool | None = None
    surety_bond: bool | None = None


class CriterionOut(BaseModel):
    text: str
    category: str
    amount: float | None = None
    years: float | None = None
    count: int | None = None
    item: str | None = None
    page: int | None = None
    document: str | None = None
    unconfirmed: bool = False
    status: Literal["meet", "fail", "unsure"]
    reason: str
    yours: str | None = None


class EligibilityOut(BaseModel):
    overall: Literal["eligible", "not_eligible", "check", "unknown"]
    criteria: list[CriterionOut]
    counts: dict[str, int]
    profile_gaps: list[str]
    source: Literal["ai", "fields", "none"]
