"""Cached answers of the company register (GLEIF).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_cache",
        sa.Column("cache_key", sa.String(200), primary_key=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_company_cache_fetched", "company_cache", ["fetched_at"])


def downgrade() -> None:
    op.drop_index("ix_company_cache_fetched", table_name="company_cache")
    op.drop_table("company_cache")
