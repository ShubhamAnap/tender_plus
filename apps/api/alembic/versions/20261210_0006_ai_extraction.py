"""AI extraction (Phase 3 step 2): extracted_fields.clauses and the ai_call spend log

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10 22:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("extracted_fields", sa.Column("clauses", postgresql.JSONB(), nullable=False, server_default="{}"))
    op.create_table(
        "ai_call",
        sa.Column("tender_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("purpose", sa.String(40), nullable=False, server_default="extract"),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_inr", sa.Float(), nullable=False, server_default="0"),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default="false", nullable=False),
        sa.ForeignKeyConstraint(["tender_id"], ["tender.id"], name=op.f("fk_ai_call_tender_id_tender"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["user_account.id"], name=op.f("fk_ai_call_user_id_user_account"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_call")),
    )
    op.create_index(op.f("ix_ai_call_org_id"), "ai_call", ["org_id"], unique=False)
    op.create_index(op.f("ix_ai_call_tender_id"), "ai_call", ["tender_id"], unique=False)
    op.create_index("ix_ai_call_org_created", "ai_call", ["org_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("ai_call")
    op.drop_column("extracted_fields", "clauses")
