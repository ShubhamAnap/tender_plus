from __future__ import annotations

import uuid
from datetime import date, datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORM, UserMini
from app.schemas.tenders import TenderListItem

# ---------------------------------------------------------------- alerts

Frequency = Literal["instant", "hourly", "daily_digest", "weekly"]
# WhatsApp is optional and non-blocking (plan §7.11): if not configured it is skipped, failures never block other channels.
Channel = Literal["email", "in_app", "push", "whatsapp"]
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def clean_send_times(v: list[str] | None) -> list[str] | None:
    """HH:MM in IST, rounded down to the 15-minute dispatch slot, de-duplicated, at most 4 a day."""
    if v is None:
        return None
    out: list[str] = []
    for t in v:
        m = _HHMM.match((t or "").strip())
        if not m:
            raise ValueError(f"Send time '{t}' must look like 09:00")
        slot = f"{m.group(1)}:{int(m.group(2)) // 15 * 15:02d}"
        if slot not in out:
            out.append(slot)
    if len(out) > 4:
        raise ValueError("At most 4 send times a day")
    return sorted(out)


class ProfileBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    match_mode: Literal["any", "all", "phrase"] = "any"
    states: list[str] = Field(default_factory=list)
    portals: list[str] = Field(default_factory=list)
    buyers: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    min_value: float | None = None
    max_value: float | None = None
    max_emd: float | None = None
    min_days_to_deadline: int | None = Field(default=None, ge=0, le=365)
    frequency: Frequency = "daily_digest"
    channels: list[Channel] = Field(default_factory=lambda: ["email", "in_app"])
    recipients: list[str] = Field(default_factory=list)
    send_times: list[str] = Field(default_factory=lambda: ["09:00", "17:00"])
    attach_documents: bool = True
    result_alerts: bool = True
    active: bool = True

    _times = field_validator("send_times")(clean_send_times)


class ProfileCreate(ProfileBase):
    pass


class ProfileUpdate(BaseModel):
    name: str | None = None
    include_keywords: list[str] | None = None
    exclude_keywords: list[str] | None = None
    match_mode: Literal["any", "all", "phrase"] | None = None
    states: list[str] | None = None
    portals: list[str] | None = None
    buyers: list[str] | None = None
    categories: list[str] | None = None
    min_value: float | None = None
    max_value: float | None = None
    max_emd: float | None = None
    min_days_to_deadline: int | None = None
    frequency: Frequency | None = None
    channels: list[Channel] | None = None
    recipients: list[str] | None = None
    send_times: list[str] | None = None
    attach_documents: bool | None = None
    result_alerts: bool | None = None
    active: bool | None = None

    _times = field_validator("send_times")(clean_send_times)


class ProfileOut(ProfileBase, ORM):
    id: uuid.UUID
    user: UserMini
    matches_7d: int = 0
    last_sent_at: datetime | None = None
    created_at: datetime
    is_demo: bool


class PreviewOut(BaseModel):
    matches_7d: int
    matches_open: int
    sample: list[TenderListItem]


class TestSendOut(BaseModel):
    ok: bool
    recipients: list[str]
    tenders: int
    message: str


class AlertLogOut(ORM):
    id: uuid.UUID
    profile_id: uuid.UUID
    profile_name: str
    tender_id: uuid.UUID | None
    tender_title: str | None
    channel: str
    kind: str
    recipients: list[str]
    subject: str | None
    sent_at: datetime | None
    status: str
    error: str | None
    opened_at: datetime | None


# ---------------------------------------------------------------- results / competitors


class ResultSummary(BaseModel):
    tender_id: uuid.UUID
    tender_title: str
    ref_no: str | None
    buyer: str | None
    state: str | None
    portal: str
    tender_value: float | None
    result_date: datetime | None
    bidders_count: int
    l1_bidder_id: uuid.UUID | None
    l1_bidder: str | None
    l1_price: float | None
    l2_bidder_id: uuid.UUID | None = None
    l2_bidder: str | None = None
    l2_price: float | None
    our_rank: int | None
    our_price: float | None
    awarded_value: float | None
    winner: str | None
    is_demo: bool


class ManualResultRow(BaseModel):
    bidder_id: uuid.UUID | None = None
    bidder_name: str | None = Field(default=None, max_length=300)
    rank: int | None = Field(default=None, ge=1, le=200)
    quoted_price: float | None = Field(default=None, ge=0)
    technical_status: Literal["qualified", "disqualified", "unknown"] = "qualified"
    is_winner: bool = False


class ManualResultIn(BaseModel):
    tender_id: uuid.UUID
    rows: list[ManualResultRow] = Field(min_length=1, max_length=100)
    awarded_value: float | None = None
    award_date: date | None = None
    source_url: str | None = None
    replace_existing: bool = True


class CompetitorListItem(BaseModel):
    id: uuid.UUID
    name: str
    aliases: list[str]
    state: str | None
    is_us: bool
    watched: bool = False
    participated: int
    wins: int
    win_rate: float
    avg_discount_pct: float | None
    states_active: int
    last_seen: datetime | None
    is_demo: bool


class Point(BaseModel):
    label: str
    value: float


class SeriesPoint(BaseModel):
    period: str
    values: dict[str, float]


class HeadToHead(BaseModel):
    tender_id: uuid.UUID
    tender_title: str
    date: datetime | None
    their_rank: int | None
    their_price: float | None
    our_rank: int | None
    our_price: float | None
    winner: str  # "them" | "us" | "other"
    gap_pct: float | None


class PriceHistoryPoint(BaseModel):
    item: str
    date: datetime | None
    unit_price: float
    rank: int | None
    tender_id: uuid.UUID


class CompetitorRecentResult(BaseModel):
    tender_id: uuid.UUID
    tender_title: str
    buyer: str | None
    date: datetime | None
    rank: int | None
    quoted_price: float | None
    is_winner: bool


class CompetitorProfile(BaseModel):
    id: uuid.UUID
    name: str
    normalised_name: str
    aliases: list[str]
    gstin: str | None
    state: str | None
    is_us: bool
    watched: bool = False
    notes: str | None
    is_demo: bool
    participated: int
    wins: int
    win_rate: float
    avg_discount_pct: float | None
    total_won_value: float
    timeline: list[SeriesPoint]
    head_to_head: list[HeadToHead]
    h2h_summary: dict[str, float]
    top_buyers: list[Point]
    states: list[Point]
    categories: list[Point]
    price_history: list[PriceHistoryPoint]
    recent: list[CompetitorRecentResult]


class CompareBidder(BaseModel):
    id: uuid.UUID
    name: str
    is_us: bool
    participated: int
    won: int
    lost: int
    disqualified: int
    win_rate: float
    won_value: float
    avg_discount_pct: float | None
    avg_rank: float | None
    top_states: list[Point]


class CompareEntry(BaseModel):
    bidder_id: uuid.UUID
    rank: int | None
    quoted_price: float | None
    is_winner: bool
    technical_status: str


class CompareTender(BaseModel):
    tender_id: uuid.UUID
    tender_title: str
    buyer: str | None
    state: str | None
    date: datetime | None
    tender_value: float | None
    entries: list[CompareEntry]


class CompareOut(BaseModel):
    bidders: list[CompareBidder]
    common: list[CompareTender]
    common_count: int


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class AskOut(BaseModel):
    answer: str
    interpreted: dict[str, Any]
    tenders: list[TenderListItem]
    total: int
    mode: str  # "demo-rules" (Phase 0) | "claude" (Phase 3)
    explore_url: str


class MergeIn(BaseModel):
    target_id: uuid.UUID
    source_ids: list[uuid.UUID] = Field(min_length=1)


class MergeSuggestion(BaseModel):
    a_id: uuid.UUID
    a_name: str
    b_id: uuid.UUID
    b_name: str
    similarity: float


class CompetitorUpdate(BaseModel):
    name: str | None = None
    aliases: list[str] | None = None
    gstin: str | None = None
    state: str | None = None
    notes: str | None = None
    watched: bool | None = None


# ---------------------------------------------------------------- results queue


class QueueItemOut(BaseModel):
    id: uuid.UUID
    tender: TenderListItem
    url: str
    reason: str
    status: str
    assignee: UserMini | None
    captured_at: datetime | None
    created_at: datetime
    is_demo: bool


class ParsedRow(BaseModel):
    rank: int | None
    bidder_name: str
    quoted_price: float | None
    technical_status: str = "qualified"
    matched_bidder_id: uuid.UUID | None = None
    matched_bidder_name: str | None = None


class ParseOut(BaseModel):
    rows: list[ParsedRow]
    warnings: list[str]


class CaptureIn(BaseModel):
    rows: list[ParsedRow] = Field(min_length=1)
    awarded_value: float | None = None
    html: str | None = None


class QueueAssignIn(BaseModel):
    assigned_to: uuid.UUID | None


class BulkIdsIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1)


# ---------------------------------------------------------------- sources


class SourceOut(ORM):
    id: uuid.UUID
    code: str
    name: str
    family: str
    base_url: str
    state: str | None
    enabled: bool
    schedule_cron: str | None
    last_run_at: datetime | None
    last_status: str | None
    last_count: int | None
    health: str
    requires_india_ip: bool
    config: dict[str, Any]
    tenders_total: int = 0
    tenders_7d: int = 0
    is_demo: bool
    cooldown_until: datetime | None = None
    cooldown_reason: str | None = None
    requests_today: int = 0
    active_run: str | None = None  # queued | running | stopping


class ScrapingStatus(BaseModel):
    paused: bool
    paused_by: str | None = None
    paused_at: datetime | None = None
    daily_request_cap: int
    running: int = 0


class ScrapingUpdate(BaseModel):
    daily_request_cap: int = Field(ge=100, le=50_000)


class SourceUpdate(BaseModel):
    enabled: bool | None = None
    schedule_cron: str | None = None
    name: str | None = None
    config: dict[str, Any] | None = None


class SourceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    base_url: str = Field(pattern=r"^https?://")
    state: str | None = None
    schedule_cron: str | None = "0 9,17 * * *"
    selectors: dict[str, str] = Field(default_factory=dict)


class SelectorTestIn(BaseModel):
    url: str = Field(pattern=r"^https?://")
    selectors: dict[str, str]


class SelectorTestOut(BaseModel):
    ok: bool
    count: int
    sample: list[dict[str, str | None]]
    error: str | None = None


class CrawlRunOut(ORM):
    id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    status: str
    items_new: int
    items_updated: int
    errors: int
    log: str


# ---------------------------------------------------------------- misc


class SavedViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    page: str = "tenders"
    filters: dict[str, Any] = Field(default_factory=dict)
    columns: list[str] = Field(default_factory=list)
    is_default: bool = False


class SavedViewOut(SavedViewIn, ORM):
    id: uuid.UUID
    created_at: datetime


class NotificationOut(ORM):
    id: uuid.UUID
    kind: str
    title: str
    body: str | None
    link: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int
    page: int
    page_size: int


class SearchHit(BaseModel):
    type: Literal["tender", "competitor", "buyer"]
    id: uuid.UUID
    title: str
    subtitle: str | None = None


class Lookups(BaseModel):
    portals: list[dict[str, Any]]
    states: list[str]
    categories: list[str]
    statuses: list[str]
    stages: list[str]
    users: list[UserMini]
    keywords: list[str]
    queue_pending: int
    unread_notifications: int


class SettingOut(BaseModel):
    key: str
    value: dict[str, Any]
    updated_at: datetime | None = None


class SmtpTestIn(BaseModel):
    to: EmailStr


class GoogleConnectOut(BaseModel):
    url: str


__all__ = ["UserMini"]


class DocumentPageOut(BaseModel):
    page_no: int
    text: str
    ocr: bool


class DocumentTextOut(BaseModel):
    id: uuid.UUID
    name: str
    text_status: str
    text_error: str | None
    pages_total: int | None
    ocr_pages: int
    pages: list[DocumentPageOut]
