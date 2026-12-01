"""Add price_records (versioned provider prices) and price_syncs.

Revision ID: 007_price_records
Revises: 006_project_canvases
Create Date: 2026-12-01 22:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "007_price_records"
down_revision: str | None = "006_project_canvases"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "price_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("service", sa.String(80), nullable=False),
        sa.Column("region", sa.String(40), nullable=False),
        sa.Column("sku", sa.String(160), nullable=False),
        sa.Column("resource", sa.String(60), nullable=False),
        sa.Column("unit", sa.String(24), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("unit_price", sa.Numeric(24, 12), nullable=False),
        sa.Column("tier_from", sa.Numeric(24, 4), nullable=False),
        sa.Column("pricing_model", sa.String(16), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_price_records_current",
        "price_records",
        ["provider", "region", "resource", "pricing_model", "tier_from"],
        unique=True,
        postgresql_where=sa.text("valid_to IS NULL"),
    )
    op.create_table(
        "price_syncs",
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("service", sa.String(80), nullable=False),
        sa.Column("region", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("found", sa.Integer(), nullable=False),
        sa.Column("changed", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("etag", sa.String(160), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("succeeded_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("provider", "service", "region"),
    )


def downgrade() -> None:
    op.drop_table("price_syncs")
    op.drop_index("uq_price_records_current", table_name="price_records")
    op.drop_table("price_records")
