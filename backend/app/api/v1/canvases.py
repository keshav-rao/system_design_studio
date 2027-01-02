"""REST API router for saved canvases."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    enforce_ip_rate_limit,
    get_actor_user,
    get_demo_session_hash,
    get_optional_actor_user,
    get_optional_demo_session_hash,
    resolve_project_access,
)
from app.models.project import Project, ProjectCanvas, User
from app.repositories import ProjectRepository
from app.repositories.canvas_repository import CanvasConflictError, CanvasRepository
from app.repositories.mongo_repository import MongoDocumentStore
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
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> dict[str, uuid.UUID]:
    project, _ = await resolve_project_access(
        await ProjectRepository(db).get(project_id),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="owner",
    )
    if not await ProjectRepository(db).delete(project.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return {"deleted": project.id}


@router.post("/canvases", response_model=CanvasSaved, status_code=201)
async def create_canvas(
    req: CanvasSave,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasSaved:
    project, canvas = await CanvasRepository(db).create(
        req,
        session_token_hash=session_hash if user is None else None,
        user_id=user.id if user is not None else None,
    )
    await MongoDocumentStore().archive_canvas_snapshot(
        project_id=str(project.id),
        revision=canvas.revision,
        owner_id=str(project.user_id) if project.user_id else None,
        document=canvas.document,
    )
    return _saved(project, canvas)


@router.get("/{project_id}/canvas", response_model=CanvasResponse)
async def get_canvas(
    project_id: uuid.UUID,
    user: User | None = Depends(get_optional_actor_user),
    session_hash: str | None = Depends(get_optional_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasResponse:
    project, _ = await resolve_project_access(
        await ProjectRepository(db).get(project_id),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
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
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
) -> CanvasSaved:
    project, _ = await resolve_project_access(
        await ProjectRepository(db).get(project_id),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    try:
        result = await CanvasRepository(db).save(project.id, req)
    except CanvasConflictError as e:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This canvas was changed somewhere else."
        ) from e
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    saved_project, saved_canvas = result
    await MongoDocumentStore().archive_canvas_snapshot(
        project_id=str(saved_project.id),
        revision=saved_canvas.revision,
        owner_id=str(saved_project.user_id) if saved_project.user_id else None,
        document=saved_canvas.document,
    )
    return _saved(saved_project, saved_canvas)
