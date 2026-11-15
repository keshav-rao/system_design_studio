"""Add architecture_ir column to designs table for Canonical Architecture IR v2.0

Revision ID: 005_canonical_ir
Revises: 004_normalized
Create Date: 2026-11-15 22:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "005_canonical_ir"
down_revision: str | None = "004_normalized"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    # Add architecture_ir JSONB column to designs table
    op.add_column(
        "designs",
        sa.Column(
            "architecture_ir",
            JSONB,
            nullable=True,
            comment="Canonical Architecture IR v2.0 JSON document",
        ),
    )
    # Create GIN index on PostgreSQL for fast JSON queries if supported
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_index(
            "ix_designs_architecture_ir",
            "designs",
            ["architecture_ir"],
            postgresql_using="gin",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_index("ix_designs_architecture_ir", table_name="designs")
    op.drop_column("designs", "architecture_ir")
