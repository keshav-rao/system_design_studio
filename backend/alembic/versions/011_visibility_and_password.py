"""Add user password_hash and project visibility / app_name / discovery state.

Revision ID: 011_project_visibility_and_auth_password
Revises: 010_oauth_users_sharing_cdc
Create Date: 2027-01-02 14:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "011_visibility_and_password"
down_revision: str | None = "010_oauth_users_sharing_cdc"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))

    op.add_column("projects", sa.Column("app_name", sa.String(length=120), nullable=True))
    op.add_column(
        "projects",
        sa.Column(
            "is_public",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index("ix_projects_is_public", "projects", ["is_public"])
    op.add_column(
        "projects",
        sa.Column(
            "discovery_questions",
            json_type,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "discovery_answers",
            json_type,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("projects", "discovery_answers")
    op.drop_column("projects", "discovery_questions")
    op.drop_index("ix_projects_is_public", table_name="projects")
    op.drop_column("projects", "is_public")
    op.drop_column("projects", "app_name")
    op.drop_column("users", "password_hash")
