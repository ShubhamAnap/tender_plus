"""Document text reading (Phase 3): per-page text, OCR count and status on tender documents

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10 20:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tender_document", sa.Column("text_status", sa.String(20), nullable=False, server_default="pending"))
    op.add_column("tender_document", sa.Column("ocr_pages", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tender_document", sa.Column("text_error", sa.String(300), nullable=True))
    # Documents read before this step (GeM bid PDFs) were parsed but their text was not kept: read again.
    op.execute("UPDATE tender_document SET text_status = CASE WHEN is_demo THEN 'done' ELSE 'pending' END")
    op.create_table(
        "document_page",
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("ocr", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default="false", nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["tender_document.id"], name=op.f("fk_document_page_document_id_tender_document"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_page")),
        sa.UniqueConstraint("document_id", "page_no", name="uq_document_page_document_page"),
    )
    op.create_index(op.f("ix_document_page_org_id"), "document_page", ["org_id"], unique=False)
    op.create_index(op.f("ix_document_page_document_id"), "document_page", ["document_id"], unique=False)


def downgrade() -> None:
    op.drop_table("document_page")
    for col in ("text_error", "ocr_pages", "text_status"):
        op.drop_column("tender_document", col)
