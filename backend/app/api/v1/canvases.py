"""REST API router for saved canvases."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    enforce_ip_rate_limit,
    get_demo_session_hash,
    verify_project_access,
)
from app.models.project import Project, ProjectCanvas
from app.repositories import ProjectRepository
from app.repositories.canvas_repository import CanvasConflictError, CanvasRepository
from app.schemas.canvas import CanvasResponse, CanvasSave, CanvasSaved

router = APIRouter(prefix="/projects", tags=["canvases"])


def _saved(project: Project, canvas: ProjectCanvas) -> CanvasSaved:
    return CanvasSaved(
        project_id=project.id,
        name=project.name,
        revision=canvas.revision,
        updated_at=canvas.updated_at,
    )


@router.delete("/{project_id}", summary="Permanently delete a project")
async def delete_project(
    project_id: uuid.UUID,
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> dict[str, uuid.UUID]:
    project = verify_project_access(
        await ProjectRepository(db).get(project_id), session_hash
    )
    if not await ProjectRepository(db).delete(project.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return {"deleted": project.id}


@router.post("/canvases", response_model=CanvasSaved, status_code=201)
async def create_canvas(
    req: CanvasSave,
    _rate: None = Depends(enforce_ip_rate_limit),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasSaved:
    return _saved(
        *await CanvasRepository(db).create(req, session_token_hash=session_hash)
    )


@router.get("/{project_id}/canvas", response_model=CanvasResponse)
async def get_canvas(
    project_id: uuid.UUID,
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasResponse:
    project = verify_project_access(
        await ProjectRepository(db).get(project_id), session_hash
    )
    canvas = await CanvasRepository(db).get(project.id)
    if canvas is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No saved canvas.")
    return CanvasResponse(
        **_saved(project, canvas).model_dump(),
        design_version=canvas.design_version,
        document=canvas.document,
    )


@router.put("/{project_id}/canvas", response_model=CanvasSaved)
async def save_canvas(
    project_id: uuid.UUID,
    req: CanvasSave,
    _rate: None = Depends(enforce_ip_rate_limit),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasSaved:
    project = verify_project_access(
        await ProjectRepository(db).get(project_id), session_hash
    )
    try:
        result = await CanvasRepository(db).save(project.id, req)
    except CanvasConflictError as e:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This canvas was changed somewhere else."
        ) from e
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return _saved(*result)
