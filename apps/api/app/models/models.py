"""SQLAlchemy models — section 6 of the master plan.

Every table has id (uuid), org_id, created_at, updated_at and is_demo (see CommonMixin).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CommonMixin

Money = Numeric(16, 2)


def _uuid_fk(target: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True) -> Any:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index
    )


# ---------------------------------------------------------------- users


class User(CommonMixin, Base):
    __tablename__ = "user_account"

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="analyst")  # admin|manager|analyst|viewer
    phone: Mapped[str | None] = mapped_column(String(40))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    notification_prefs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # appearance etc.
    theme: Mapped[str] = mapped_column(String(10), default="system")
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- sources


class SourcePortal(CommonMixin, Base):
    __tablename__ = "source_portal"

    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    family: Mapped[str] = mapped_column(String(30))  # gem|gepnic|cppp|html_list|tenderwizard|manual|apify
    base_url: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str | None] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule_cron: Mapped[str | None] = mapped_column(String(100))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(30))
    last_count: Mapped[int | None] = mapped_column(Integer)
    health: Mapped[str] = mapped_column(String(10), default="ok")  # ok|warning|down
    requires_india_ip: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # css selectors etc.


class CrawlRun(CommonMixin, Base):
    __tablename__ = "crawl_run"

    portal_id: Mapped[uuid.UUID] = _uuid_fk("source_portal.id")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|success|failed|partial
    items_new: Mapped[int] = mapped_column(Integer, default=0)
    items_updated: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[str] = mapped_column(Text, default="")

    portal: Mapped[SourcePortal] = relationship()


# ---------------------------------------------------------------- buyers & tenders


class Organisation(CommonMixin, Base):
    """A buyer organisation (not the tenant)."""

    __tablename__ = "organisation"

    name: Mapped[str] = mapped_column(String(300))
    normalised_name: Mapped[str] = mapped_column(String(300), index=True)
    ministry: Mapped[str | None] = mapped_column(String(300))
    department: Mapped[str | None] = mapped_column(String(300))
    state: Mapped[str | None] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(20), default="state")  # central|state|psu|agency|private


class Tender(CommonMixin, Base):
    __tablename__ = "tender"
    __table_args__ = (
        UniqueConstraint("portal_id", "portal_tender_id", name="uq_tender_portal_tender"),
        Index("ix_tender_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_tender_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    portal_id: Mapped[uuid.UUID] = _uuid_fk("source_portal.id", ondelete="RESTRICT")
    buyer_id: Mapped[uuid.UUID | None] = _uuid_fk("organisation.id", ondelete="SET NULL", nullable=True)
    ref_no: Mapped[str | None] = mapped_column(String(200), index=True)
    portal_tender_id: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="goods")  # goods|works|services
    # Addendum A7: open|limited|single|global|pac
    tender_type: Mapped[str] = mapped_column(String(20), default="open", server_default="open", index=True)
    startup_exempt: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    surety_bond_allowed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    product_tags: Mapped[list[str]] = mapped_column(ARRAY(String(80)), default=list)
    tender_value: Mapped[Decimal | None] = mapped_column(Money)
    emd_amount: Mapped[Decimal | None] = mapped_column(Money)
    emd_exempt_msme: Mapped[bool] = mapped_column(Boolean, default=False)
    doc_fee: Mapped[Decimal | None] = mapped_column(Money)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    bid_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bid_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    bid_open_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prebid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(300))
    state: Mapped[str | None] = mapped_column(String(80), index=True)
    district: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    content_hash: Mapped[str | None] = mapped_column(String(64))
    snapshot_key: Mapped[str | None] = mapped_column(String(500))
    relevance_score: Mapped[int] = mapped_column(Integer, default=0, index=True)  # keyword score, combined with ai_score once checked
    keyword_score: Mapped[int | None] = mapped_column(Integer)  # dictionary score as last computed by a crawl
    ai_relevant: Mapped[bool | None] = mapped_column(Boolean)  # None = not checked; False = AI (or a user) says not for us
    ai_score: Mapped[int | None] = mapped_column(Integer)
    ai_reason: Mapped[str | None] = mapped_column(String(300))
    ai_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(ref_no, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(description, '')), 'B')",
            persisted=True,
        ),
    )
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # last look at the portal's result page
    # GeM reverse auction that followed this bid (its final prices replace the bid result)
    ra_number: Mapped[str | None] = mapped_column(String(60))
    ra_portal_id: Mapped[str | None] = mapped_column(String(40))
    ra_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ra_result_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    portal: Mapped[SourcePortal] = relationship(lazy="joined")
    buyer: Mapped[Organisation | None] = relationship(lazy="joined")
    documents: Mapped[list[TenderDocument]] = relationship(
        back_populates="tender", cascade="all, delete-orphan", order_by="TenderDocument.created_at"
    )
    corrigenda: Mapped[list[Corrigendum]] = relationship(
        back_populates="tender", cascade="all, delete-orphan", order_by="Corrigendum.published_at"
    )
    extracted: Mapped[ExtractedFields | None] = relationship(
        back_populates="tender", cascade="all, delete-orphan", uselist=False
    )
    results: Mapped[list[BidResult]] = relationship(
        back_populates="tender", cascade="all, delete-orphan", order_by="BidResult.rank"
    )
    tracking: Mapped[BidTracking | None] = relationship(
        back_populates="tender", cascade="all, delete-orphan", uselist=False
    )


class TenderFavourite(CommonMixin, Base):
    """Addendum A8: per-user starred tenders (Favourite tab)."""

    __tablename__ = "tender_favourite"
    __table_args__ = (UniqueConstraint("user_id", "tender_id", name="uq_tender_favourite_user_tender"),)

    user_id: Mapped[uuid.UUID] = _uuid_fk("user_account.id")
    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")


class TenderDuplicate(CommonMixin, Base):
    __tablename__ = "tender_duplicate"
    __table_args__ = (UniqueConstraint("primary_id", "duplicate_id", name="uq_tender_duplicate_pair"),)

    primary_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    duplicate_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    reason: Mapped[str] = mapped_column(String(40), default="ref_no")  # ref_no|title_similarity|manual
    similarity: Mapped[float | None] = mapped_column(Float)


class TenderDocument(CommonMixin, Base):
    __tablename__ = "tender_document"

    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="other")  # nit|boq|corrigendum|bid_doc|other
    url: Mapped[str] = mapped_column(String(1000), default="")
    storage_key: Mapped[str | None] = mapped_column(String(500))
    pages: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    text_extracted: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 3 text reading: pending|done|no_file|needs_ocr|failed (see app/services/documents.py)
    text_status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    ocr_pages: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    text_error: Mapped[str | None] = mapped_column(String(300))

    tender: Mapped[Tender] = relationship(back_populates="documents")


class DocumentPage(CommonMixin, Base):
    """Text of one page of a tender document (for extraction with page references and full-text search)."""

    __tablename__ = "document_page"
    __table_args__ = (UniqueConstraint("document_id", "page_no", name="uq_document_page_document_page"),)

    document_id: Mapped[uuid.UUID] = _uuid_fk("tender_document.id")
    page_no: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    ocr: Mapped[bool] = mapped_column(Boolean, default=False)


class Corrigendum(CommonMixin, Base):
    __tablename__ = "corrigendum"

    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(String(500))
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # [{field, old, new}]
    document_id: Mapped[uuid.UUID | None] = _uuid_fk(
        "tender_document.id", ondelete="SET NULL", nullable=True, index=False
    )

    tender: Mapped[Tender] = relationship(back_populates="corrigenda")


class ExtractedFields(CommonMixin, Base):
    __tablename__ = "extracted_fields"

    tender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tender.id", ondelete="CASCADE"), unique=True
    )
    emd: Mapped[Decimal | None] = mapped_column(Money)
    tender_value: Mapped[Decimal | None] = mapped_column(Money)
    turnover_req: Mapped[Decimal | None] = mapped_column(Money)
    experience_req: Mapped[str | None] = mapped_column(Text)
    oem_required: Mapped[bool | None] = mapped_column(Boolean)
    msme_exemption: Mapped[bool | None] = mapped_column(Boolean)
    make_in_india_clause: Mapped[bool | None] = mapped_column(Boolean)
    bid_validity_days: Mapped[int | None] = mapped_column(Integer)
    performance_security_pct: Mapped[float | None] = mapped_column(Float)
    boq_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    key_dates: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    eligibility_summary: Mapped[str | None] = mapped_column(Text)
    page_refs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # field -> page number
    # Phase 3 AI extraction: warranty, payment terms, delivery period, doc fee, location, sources {field: {document_id, document, page}},
    # unconfirmed [fields whose amount was not found on the cited page]
    clauses: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    confidence: Mapped[float | None] = mapped_column(Float)
    model: Mapped[str | None] = mapped_column(String(80))
    verified_by_user_id: Mapped[uuid.UUID | None] = _uuid_fk(
        "user_account.id", ondelete="SET NULL", nullable=True, index=False
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tender: Mapped[Tender] = relationship(back_populates="extracted")


class AiCall(CommonMixin, Base):
    """One paid AI request: what it cost and whether it worked (monthly budget = sum of cost_inr this month)."""

    __tablename__ = "ai_call"

    tender_id: Mapped[uuid.UUID | None] = _uuid_fk("tender.id", ondelete="SET NULL", nullable=True)
    user_id: Mapped[uuid.UUID | None] = _uuid_fk("user_account.id", ondelete="SET NULL", nullable=True, index=False)
    purpose: Mapped[str] = mapped_column(String(40), default="extract")
    model: Mapped[str] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_inr: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(String(300))


# ---------------------------------------------------------------- competitors & results


class Bidder(CommonMixin, Base):
    __tablename__ = "bidder"
    __table_args__ = (
        Index(
            "ix_bidder_normalised_trgm",
            "normalised_name",
            postgresql_using="gin",
            postgresql_ops={"normalised_name": "gin_trgm_ops"},
        ),
    )

    name: Mapped[str] = mapped_column(String(300))
    normalised_name: Mapped[str] = mapped_column(String(300), index=True)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(300)), default=list)
    gstin: Mapped[str | None] = mapped_column(String(20))
    state: Mapped[str | None] = mapped_column(String(80))
    is_us: Mapped[bool] = mapped_column(Boolean, default=False)
    watched: Mapped[bool] = mapped_column(Boolean, default=False)  # result alerts when this competitor bids
    notes: Mapped[str | None] = mapped_column(Text)


class BidResult(CommonMixin, Base):
    __tablename__ = "bid_result"
    __table_args__ = (Index("ix_bid_result_bidder_tender", "bidder_id", "tender_id"),)

    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    bidder_id: Mapped[uuid.UUID] = _uuid_fk("bidder.id", ondelete="RESTRICT", index=False)
    rank: Mapped[int | None] = mapped_column(Integer)
    quoted_price: Mapped[Decimal | None] = mapped_column(Money)
    technical_status: Mapped[str] = mapped_column(String(20), default="qualified")
    is_winner: Mapped[bool] = mapped_column(Boolean, default=False)
    awarded_value: Mapped[Decimal | None] = mapped_column(Money)
    award_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(20), default="scraped")  # scraped|manual|apify|queue
    source_url: Mapped[str | None] = mapped_column(String(1000))

    tender: Mapped[Tender] = relationship(back_populates="results")
    bidder: Mapped[Bidder] = relationship(lazy="joined")


# ---------------------------------------------------------------- alerts


class KeywordProfile(CommonMixin, Base):
    __tablename__ = "keyword_profile"

    user_id: Mapped[uuid.UUID] = _uuid_fk("user_account.id")
    name: Mapped[str] = mapped_column(String(200))
    include_keywords: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list)
    exclude_keywords: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list)
    match_mode: Mapped[str] = mapped_column(String(10), default="any")  # any|all|phrase
    states: Mapped[list[str]] = mapped_column(ARRAY(String(80)), default=list)
    portals: Mapped[list[str]] = mapped_column(ARRAY(String(50)), default=list)  # portal codes
    buyers: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)  # organisation ids
    categories: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=list)
    min_value: Mapped[Decimal | None] = mapped_column(Money)
    max_value: Mapped[Decimal | None] = mapped_column(Money)
    max_emd: Mapped[Decimal | None] = mapped_column(Money)
    min_days_to_deadline: Mapped[int | None] = mapped_column(Integer)
    frequency: Mapped[str] = mapped_column(String(20), default="daily_digest")
    channels: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=lambda: ["email", "in_app"])
    recipients: Mapped[list[str]] = mapped_column(ARRAY(String(320)), default=list)
    send_times: Mapped[list[str]] = mapped_column(ARRAY(String(5)), default=lambda: ["09:00", "17:00"])  # IST, digests
    attach_documents: Mapped[bool] = mapped_column(Boolean, default=True)  # links to bid document + corrigenda
    result_alerts: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    user: Mapped[User] = relationship(lazy="joined")


class AlertLog(CommonMixin, Base):
    __tablename__ = "alert_log"
    # "Never send the same tender twice for the same profile" (test sends are exempt).
    __table_args__ = (
        Index(
            "uq_alert_log_profile_tender_channel",
            "profile_id",
            "tender_id",
            "channel",
            unique=True,
            postgresql_where=text("kind <> 'test'"),
        ),
    )

    profile_id: Mapped[uuid.UUID] = _uuid_fk("keyword_profile.id")
    tender_id: Mapped[uuid.UUID | None] = _uuid_fk("tender.id", nullable=True)
    channel: Mapped[str] = mapped_column(String(20), default="email")
    kind: Mapped[str] = mapped_column(String(20), default="instant")  # instant|digest|test
    recipients: Mapped[list[str]] = mapped_column(ARRAY(String(320)), default=list)
    subject: Mapped[str | None] = mapped_column(String(500))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="sent")  # sent|failed|queued
    error: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped[KeywordProfile] = relationship(lazy="joined")


# ---------------------------------------------------------------- tracking


class BidTracking(CommonMixin, Base):
    __tablename__ = "bid_tracking"

    tender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tender.id", ondelete="CASCADE"), unique=True
    )
    stage: Mapped[str] = mapped_column(String(20), default="identified", index=True)
    position: Mapped[float] = mapped_column(Float, default=0)  # ordering inside a kanban column
    owner_user_id: Mapped[uuid.UUID | None] = _uuid_fk("user_account.id", ondelete="SET NULL", nullable=True)
    our_quote: Mapped[Decimal | None] = mapped_column(Money)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    reminders: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    tender: Mapped[Tender] = relationship(back_populates="tracking")
    owner: Mapped[User | None] = relationship(lazy="joined")


class ResultsQueueItem(CommonMixin, Base):
    __tablename__ = "results_queue_item"

    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    url: Mapped[str] = mapped_column(String(1000))
    reason: Mapped[str] = mapped_column(String(20), default="captcha")  # captcha|login
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    assigned_to: Mapped[uuid.UUID | None] = _uuid_fk("user_account.id", ondelete="SET NULL", nullable=True)
    captured_html_key: Mapped[str | None] = mapped_column(String(500))
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tender: Mapped[Tender] = relationship(lazy="joined")
    assignee: Mapped[User | None] = relationship(lazy="joined")


# ---------------------------------------------------------------- misc


class SavedView(CommonMixin, Base):
    __tablename__ = "saved_view"

    user_id: Mapped[uuid.UUID] = _uuid_fk("user_account.id")
    name: Mapped[str] = mapped_column(String(200))
    page: Mapped[str] = mapped_column(String(50), default="tenders")
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    columns: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(CommonMixin, Base):
    __tablename__ = "audit_log"

    user_id: Mapped[uuid.UUID | None] = _uuid_fk("user_account.id", ondelete="SET NULL", nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(64), index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))

    user: Mapped[User | None] = relationship(lazy="joined")


class Notification(CommonMixin, Base):
    __tablename__ = "notification"

    user_id: Mapped[uuid.UUID] = _uuid_fk("user_account.id")
    kind: Mapped[str] = mapped_column(String(20), default="system")  # alert|corrigendum|deadline|system
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(500))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class TenderNote(CommonMixin, Base):
    __tablename__ = "tender_note"

    tender_id: Mapped[uuid.UUID] = _uuid_fk("tender.id")
    user_id: Mapped[uuid.UUID | None] = _uuid_fk("user_account.id", ondelete="SET NULL", nullable=True)
    body: Mapped[str] = mapped_column(Text)
    mentions: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)

    user: Mapped[User | None] = relationship(lazy="joined")


class AppSetting(CommonMixin, Base):
    """Key/value organisation settings: company profile, keywords dictionary, integrations, export."""

    __tablename__ = "app_setting"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_app_setting_org_key"),)

    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
