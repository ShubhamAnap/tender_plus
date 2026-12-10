"""AI relevance check (Phase 3): keyword score kept apart, AI verdict / score / reason per tender

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10 23:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tender", sa.Column("keyword_score", sa.Integer(), nullable=True))
    op.add_column("tender", sa.Column("ai_relevant", sa.Boolean(), nullable=True))
    op.add_column("tender", sa.Column("ai_score", sa.Integer(), nullable=True))
    op.add_column("tender", sa.Column("ai_reason", sa.String(300), nullable=True))
    op.add_column("tender", sa.Column("ai_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE tender SET keyword_score = relevance_score")


def downgrade() -> None:
    for col in ("ai_checked_at", "ai_reason", "ai_score", "ai_relevant", "keyword_score"):
        op.drop_column("tender", col)
