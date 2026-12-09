"""Add session_token_hash to projects for anonymous demo session isolation.

Revision ID: 009_project_session_token_hash
Revises: 008_project_memory
Create Date: 2026-12-09 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "009_project_session_token_hash"
down_revision: str | None = "008_project_memory"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("session_token_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_projects_session_token_hash",
        "projects",
        ["session_token_hash"],
    )


def downgrade() -> None:
    op.drop_index("ix_projects_session_token_hash", table_name="projects")
    op.drop_column("projects", "session_token_hash")
