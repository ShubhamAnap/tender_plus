"""Alert send times / document links / result alerts, watched competitors, GeM reverse auctions

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10 18:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "keyword_profile",
        sa.Column("send_times", postgresql.ARRAY(sa.String(5)), nullable=False, server_default=sa.text("'{09:00,17:00}'")),
    )
    op.add_column("keyword_profile", sa.Column("attach_documents", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("keyword_profile", sa.Column("result_alerts", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("bidder", sa.Column("watched", sa.Boolean(), nullable=False, server_default=sa.false()))
    # GeM reverse auction (RA) that followed the bid: number, portal id, end time; its result replaces the bid's.
    op.add_column("tender", sa.Column("ra_number", sa.String(60), nullable=True))
    op.add_column("tender", sa.Column("ra_portal_id", sa.String(40), nullable=True))
    op.add_column("tender", sa.Column("ra_end_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tender", sa.Column("ra_result_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for col in ("ra_result_at", "ra_end_at", "ra_portal_id", "ra_number"):
        op.drop_column("tender", col)
    op.drop_column("bidder", "watched")
    for col in ("result_alerts", "attach_documents", "send_times"):
        op.drop_column("keyword_profile", col)
