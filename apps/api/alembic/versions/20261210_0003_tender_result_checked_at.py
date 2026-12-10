"""tender.result_checked_at — when the portal's result page was last checked (Phase 1 GeM results)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10 11:40:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tender", sa.Column("result_checked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tender", "result_checked_at")
