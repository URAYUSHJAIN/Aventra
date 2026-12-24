"""Order-book captures: one derived summary per finished capture (never raw books or trades).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "orderbook_captures",
        sa.Column("capture_id", sa.String(length=40), nullable=False),
        sa.Column("instrument_id", sa.String(length=80), nullable=False),
        sa.Column("venue", sa.String(length=24), nullable=False),
        sa.Column("symbol", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("messages", sa.Integer(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("capture_id"),
    )
    with op.batch_alter_table("orderbook_captures", schema=None) as batch_op:
        batch_op.create_index("ix_orderbook_captures_instrument", ["instrument_id", "started_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("orderbook_captures", schema=None) as batch_op:
        batch_op.drop_index("ix_orderbook_captures_instrument")
    op.drop_table("orderbook_captures")
