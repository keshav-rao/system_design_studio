"""Data access for saved canvases."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project, ProjectCanvas
from app.repositories.project_repository import ProjectRepository
from app.schemas.canvas import CanvasSave


class CanvasConflictError(Exception):
    """The canvas changed since the editor loaded it."""


class CanvasRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, project_id: uuid.UUID) -> ProjectCanvas | None:
        return await self.db.get(ProjectCanvas, project_id, populate_existing=True)

    async def saved_at(
        self, project_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, datetime]:
        """When each project's canvas was last saved, for those that have one."""
        stmt = select(ProjectCanvas.project_id, ProjectCanvas.updated_at).where(
            ProjectCanvas.project_id.in_(project_ids)
        )
        return {row[0]: row[1] for row in (await self.db.execute(stmt)).all()}

    async def create(
        self,
        req: CanvasSave,
        session_token_hash: str | None = None,
        user_id: uuid.UUID | None = None,
    ) -> tuple[Project, ProjectCanvas]:
        """New project and its canvas in one transaction."""
        resolved_user_id = user_id
        if resolved_user_id is None and session_token_hash is None:
            resolved_user_id = (await ProjectRepository(self.db).get_or_create_default_user()).id
        project = Project(
            id=uuid.uuid4(),
            user_id=resolved_user_id,
            session_token_hash=session_token_hash,
            name=req.name,
            status="designed",
        )
        self.db.add(project)
        await self.db.flush()
        canvas = ProjectCanvas(
            project_id=project.id, revision=1, document=req.document.model_dump()
        )
        self.db.add(canvas)
        await self.db.commit()
        return project, canvas

    async def save(
        self, project_id: uuid.UUID, req: CanvasSave
    ) -> tuple[Project, ProjectCanvas] | None:
        """None when the project does not exist."""
        project = await self.db.get(Project, project_id)
        if project is None:
            return None
        now = datetime.now(UTC)
        if req.base_revision is None:
            # The primary key decides the winner of two simultaneous first saves.
            if await self.get(project_id):
                raise CanvasConflictError
            self.db.add(
                ProjectCanvas(
                    project_id=project_id,
                    revision=1,
                    design_version=req.design_version,
                    document=req.document.model_dump(),
                    updated_at=now,
                )
            )
            try:
                await self.db.flush()
            except IntegrityError as e:
                await self.db.rollback()
                raise CanvasConflictError from e
        else:
            # One statement decides the winner, so stale saves can never pass.
            result = await self.db.execute(
                update(ProjectCanvas)
                .where(
                    ProjectCanvas.project_id == project_id,
                    ProjectCanvas.revision == req.base_revision,
                )
                .values(
                    revision=req.base_revision + 1,
                    document=req.document.model_dump(),
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                await self.db.rollback()
                raise CanvasConflictError
        project.name = req.name
        project.updated_at = now
        await self.db.commit()
        canvas = await self.get(project_id)
        assert canvas is not None
        return project, canvas
