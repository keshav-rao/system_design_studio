"""Data access for projects, users, and requirements."""

import uuid
from typing import Any

from sqlalchemy import delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import (
    Design,
    Project,
    ProjectCanvas,
    ProjectShare,
    Requirement,
    User,
)
from app.services.auth.auth_service import AuthService

DEFAULT_USER_EMAIL = "local@system-design-studio"


class ProjectRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_or_create_default_user(self) -> User:
        return await AuthService.get_or_create_dev_user(self.db)

    async def create(
        self,
        name: str,
        description: str | None,
        session_token_hash: str | None = None,
        user_id: uuid.UUID | None = None,
        app_name: str | None = None,
        is_public: bool = False,
        discovery_questions: list[dict[str, Any]] | None = None,
        discovery_answers: list[dict[str, Any]] | None = None,
    ) -> Project:
        resolved_user_id = user_id
        if resolved_user_id is None and session_token_hash is None:
            resolved_user_id = (await self.get_or_create_default_user()).id
        project = Project(
            id=uuid.uuid4(),
            user_id=resolved_user_id,
            session_token_hash=session_token_hash,
            name=name,
            app_name=(app_name or "").strip()[:120] or None,
            description=description,
            is_public=bool(is_public),
            discovery_questions=discovery_questions or [],
            discovery_answers=discovery_answers or [],
            status="interviewing",
        )
        self.db.add(project)
        await self.db.commit()
        await self.db.refresh(project)
        return project

    async def list_public_with_version_counts(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[tuple[Project, int]]:
        """List all publicly published projects for the Community Library."""
        counts = (
            select(Design.project_id, func.count(Design.id).label("n"))
            .group_by(Design.project_id)
            .subquery()
        )
        stmt = (
            select(Project, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.project_id == Project.id)
            .where(Project.is_public.is_(True))
            .order_by(desc(Project.updated_at))
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.db.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def get(self, project_id: uuid.UUID) -> Project | None:
        return await self.db.get(Project, project_id)

    async def delete(self, project_id: uuid.UUID) -> bool:
        """Remove a project and everything it owns. False if it does not exist."""
        project = await self.get(project_id)
        if project is None:
            return False
        await self.db.execute(
            delete(ProjectCanvas).where(ProjectCanvas.project_id == project_id)
        )
        await self.db.delete(project)
        await self.db.commit()
        return True

    async def list_with_version_counts(
        self,
        limit: int = 50,
        offset: int = 0,
        session_token_hash: str | None = None,
        user_id: uuid.UUID | None = None,
    ) -> list[tuple[Project, int]]:
        counts = (
            select(Design.project_id, func.count(Design.id).label("n"))
            .group_by(Design.project_id)
            .subquery()
        )
        stmt = (
            select(Project, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.project_id == Project.id)
        )
        if user_id is not None:
            shared_ids = select(ProjectShare.project_id).where(
                ProjectShare.shared_with_user_id == user_id
            )
            stmt = stmt.where(
                or_(Project.user_id == user_id, Project.id.in_(shared_ids))
            )
        elif session_token_hash is not None:
            stmt = stmt.where(Project.session_token_hash == session_token_hash)
        stmt = stmt.order_by(desc(Project.created_at)).limit(limit).offset(offset)
        rows = (await self.db.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def count_versions(self, project_id: uuid.UUID) -> int:
        stmt = select(func.count(Design.id)).where(Design.project_id == project_id)
        return int((await self.db.execute(stmt)).scalar_one())

    async def set_status(self, project: Project, status: str) -> None:
        project.status = status
        await self.db.commit()

    async def upsert_requirements(
        self,
        project_id: uuid.UUID,
        values: dict[str, Any],
        assumed_keys: set[str],
    ) -> None:
        existing = {
            r.key: r
            for r in (
                await self.db.execute(
                    select(Requirement).where(Requirement.project_id == project_id)
                )
            ).scalars()
        }
        for key, value in values.items():
            row = existing.get(key)
            if row is None:
                row = Requirement(id=uuid.uuid4(), project_id=project_id, key=key)
                self.db.add(row)
            row.value = value
            row.is_assumed = key in assumed_keys
        await self.db.flush()

    async def list_requirements(self, project_id: uuid.UUID) -> list[Requirement]:
        stmt = (
            select(Requirement)
            .where(Requirement.project_id == project_id)
            .order_by(Requirement.key)
        )
        return list((await self.db.execute(stmt)).scalars())
