"""Alerts of the adaptive layer (one row per instrument and trading day).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("alert_id", sa.String(120), primary_key=True),
        sa.Column("run_id", sa.String(96), nullable=False),
        sa.Column("instrument_id", sa.String(80), nullable=False),
        sa.Column("trading_date", sa.String(10), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
    )
    op.create_index("ix_alerts_first_seen", "alerts", ["first_seen_at", "alert_id"])
    op.create_index("ix_alerts_instrument", "alerts", ["instrument_id", "first_seen_at"])


def downgrade() -> None:
    op.drop_index("ix_alerts_instrument", table_name="alerts")
    op.drop_index("ix_alerts_first_seen", table_name="alerts")
    op.drop_table("alerts")
