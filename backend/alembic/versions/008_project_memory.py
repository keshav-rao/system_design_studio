"""Add project_memory_entries for persistent RAG advisor memory.

Revision ID: 008_project_memory
Revises: 007_price_records
Create Date: 2026-12-06 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "008_project_memory"
down_revision: str | None = "007_price_records"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "project_memory_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(120), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("context_snapshot", json_type, nullable=False),
        sa.Column("recommendations", json_type, nullable=False),
        sa.Column("citations", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_project_memory_entries_project_id",
        "project_memory_entries",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_project_memory_entries_project_id", table_name="project_memory_entries"
    )
    op.drop_table("project_memory_entries")
