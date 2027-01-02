"""REST API router for Projects, Requirements Interview, and Planner."""

import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import SemanticAPIError
from app.core.security import (
    enforce_ip_rate_limit,
    get_actor_user,
    get_demo_session_hash,
    get_optional_actor_user,
    get_optional_demo_session_hash,
    resolve_project_access,
)
from app.models.project import Project, ProjectShare, User
from app.repositories import ProjectRepository
from app.repositories.canvas_repository import CanvasRepository
from app.schemas.advisor import (
    AdvisorAskRequest,
    AdvisorAskResponse,
    AdvisorMemoryResponse,
)
from app.schemas.auth import ProjectShareCreate, ProjectShareResponse
from app.schemas.capacity import ArchitectureCapacityReport, WorkloadInput
from app.schemas.cost import ArchitectureCostReport, CloudProvider
from app.schemas.patch import ArchitecturePatchRequest, PatchResultResponse
from app.schemas.planner import (
    DesignVersionResponse,
    InterviewAnswer,
    InterviewQuestion,
    InterviewRequest,
    InterviewResponse,
    PlanRequest,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
    RedesignRequest,
)
from app.services.architecture.patch_service import PatchService
from app.services.auth.auth_service import AuthService
from app.services.catalog.catalog_service import catalog_service
from app.services.cost.pricing_engine import calculate_cost_report
from app.services.guardrails.exceptions import GuardrailError
from app.services.intelligence.advisor_service import ArchitectureAdvisorService
from app.services.knowledge.service import KnowledgeService, get_knowledge_service
from app.services.planner.planner_service import PlannerService
from app.services.planner.providers.base import LLMProviderError
from app.services.simulation.capacity_model import calculate_architecture_capacity
from app.services.validator.validator_service import ValidatorService

router = APIRouter(prefix="/projects", tags=["projects", "planner"])
logger = logging.getLogger(__name__)


def get_planner_service(
    knowledge_service: KnowledgeService = Depends(get_knowledge_service),
) -> PlannerService:
    """Dependency provider for PlannerService."""
    return PlannerService(
        knowledge_service=knowledge_service,
        catalog_service=catalog_service,
        validator_service=ValidatorService(),
    )


def get_advisor_service(
    knowledge_service: KnowledgeService = Depends(get_knowledge_service),
) -> ArchitectureAdvisorService:
    """Dependency provider for context-aware RAG ArchitectureAdvisorService."""
    return ArchitectureAdvisorService(knowledge_service=knowledge_service)


def _project_response(
    project: Project,
    versions_count: int,
    canvas_saved_at: datetime | None = None,
    *,
    owner_username: str | None = None,
    access_role: str = "owner",
    shared_with_count: int = 0,
) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        app_name=project.app_name,
        description=project.description,
        is_public=bool(project.is_public),
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        versions_count=versions_count,
        has_canvas=canvas_saved_at is not None,
        canvas_saved_at=canvas_saved_at,
        owner_username=owner_username,
        access_role=access_role,
        shared_with_count=shared_with_count,
        discovery_questions=[
            InterviewQuestion.model_validate(q)
            for q in (project.discovery_questions or [])
            if isinstance(q, dict)
        ],
        discovery_answers=[
            InterviewAnswer.model_validate(a)
            for a in (project.discovery_answers or [])
            if isinstance(a, dict)
        ],
    )


# ---------------------------------------------------------------------------
# Project Lifecycle Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new system design project",
)
async def create_project(
    req: ProjectCreate,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectResponse:
    project = await planner_service.create_project(
        req,
        db,
        session_token_hash=session_hash if user is None else None,
        user_id=user.id if user is not None else None,
    )
    return _project_response(
        project,
        0,
        owner_username=user.username if user else None,
        access_role="owner",
    )


@router.get(
    "",
    response_model=list[ProjectResponse],
    summary="List all system design projects",
)
async def list_projects(
    limit: int = 50,
    offset: int = 0,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[ProjectResponse]:
    rows = await planner_service.list_projects(
        db,
        limit=limit,
        offset=offset,
        session_token_hash=session_hash if user is None else None,
        user_id=user.id if user is not None else None,
    )
    project_ids = [p.id for p, _ in rows]
    saved = await CanvasRepository(db).saved_at(project_ids)
    share_roles: dict[uuid.UUID, str] = {}
    share_counts: dict[uuid.UUID, int] = {}
    owners: dict[uuid.UUID, str | None] = {}
    if project_ids:
        owner_ids = {p.user_id for p, _ in rows if p.user_id is not None}
        if owner_ids:
            owner_rows = (
                await db.execute(
                    select(User.id, User.username).where(User.id.in_(owner_ids))
                )
            ).all()
            owners = {r[0]: r[1] for r in owner_rows}
        count_rows = (
            await db.execute(
                select(ProjectShare.project_id, func.count(ProjectShare.id))
                .where(ProjectShare.project_id.in_(project_ids))
                .group_by(ProjectShare.project_id)
            )
        ).all()
        share_counts = {r[0]: int(r[1]) for r in count_rows}
        if user is not None:
            role_rows = (
                await db.execute(
                    select(ProjectShare.project_id, ProjectShare.role).where(
                        ProjectShare.project_id.in_(project_ids),
                        ProjectShare.shared_with_user_id == user.id,
                    )
                )
            ).all()
            share_roles = {r[0]: r[1] for r in role_rows}
    return [
        _project_response(
            p,
            count,
            saved.get(p.id),
            owner_username=owners.get(p.user_id) if p.user_id else None,
            access_role=(
                "owner"
                if user is None or p.user_id == user.id
                else share_roles.get(p.id, "viewer")
            ),
            shared_with_count=share_counts.get(p.id, 0),
        )
        for p, count in rows
    ]


@router.get(
    "/public",
    response_model=list[ProjectResponse],
    summary="List publicly published projects for the Community Library",
)
async def list_public_projects(
    limit: int = 50,
    offset: int = 0,
    user: User | None = Depends(get_optional_actor_user),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[ProjectResponse]:
    rows = await planner_service.list_public_projects(db, limit=limit, offset=offset)
    project_ids = [p.id for p, _ in rows]
    saved = await CanvasRepository(db).saved_at(project_ids)
    owners: dict[uuid.UUID, str | None] = {}
    share_roles: dict[uuid.UUID, str] = {}
    if project_ids:
        owner_ids = {p.user_id for p, _ in rows if p.user_id is not None}
        if owner_ids:
            owner_rows = (
                await db.execute(
                    select(User.id, User.username).where(User.id.in_(owner_ids))
                )
            ).all()
            owners = {r[0]: r[1] for r in owner_rows}
        if user is not None:
            role_rows = (
                await db.execute(
                    select(ProjectShare.project_id, ProjectShare.role).where(
                        ProjectShare.project_id.in_(project_ids),
                        ProjectShare.shared_with_user_id == user.id,
                    )
                )
            ).all()
            share_roles = {r[0]: r[1] for r in role_rows}
    return [
        _project_response(
            p,
            count,
            saved.get(p.id),
            owner_username=owners.get(p.user_id) if p.user_id else None,
            access_role=(
                "owner"
                if user is not None and p.user_id == user.id
                else share_roles.get(p.id, "viewer")
            ),
        )
        for p, count in rows
    ]


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get project details by ID",
)
async def get_project(
    project_id: uuid.UUID,
    user: User | None = Depends(get_optional_actor_user),
    session_hash: str | None = Depends(get_optional_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectResponse:
    project, role = await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    count = await ProjectRepository(db).count_versions(project.id)
    saved = await CanvasRepository(db).saved_at([project.id])
    owner = await db.get(User, project.user_id) if project.user_id else None
    share_count = int(
        (
            await db.execute(
                select(func.count(ProjectShare.id)).where(
                    ProjectShare.project_id == project.id
                )
            )
        ).scalar_one()
    )
    return _project_response(
        project,
        count,
        saved.get(project.id),
        owner_username=owner.username if owner else None,
        access_role=role,
        shared_with_count=share_count,
    )


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Update project metadata, visibility, or discovery state (owner only)",
)
async def update_project(
    project_id: uuid.UUID,
    req: ProjectUpdate,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectResponse:
    project, role = await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="owner",
    )
    if req.name is not None:
        project.name = req.name.strip()
    if req.app_name is not None:
        project.app_name = req.app_name.strip()[:120] or None
    if req.description is not None:
        project.description = req.description
    if req.is_public is not None:
        project.is_public = req.is_public
    if req.discovery_questions is not None:
        project.discovery_questions = [q.model_dump(mode="json") for q in req.discovery_questions]
    if req.discovery_answers is not None:
        project.discovery_answers = [a.model_dump(mode="json") for a in req.discovery_answers]
    await db.commit()
    await db.refresh(project)
    count = await ProjectRepository(db).count_versions(project.id)
    saved = await CanvasRepository(db).saved_at([project.id])
    owner = await db.get(User, project.user_id) if project.user_id else None
    return _project_response(
        project,
        count,
        saved.get(project.id),
        owner_username=owner.username if owner else None,
        access_role=role,
    )


@router.get(
    "/{project_id}/shares",
    response_model=list[ProjectShareResponse],
    summary="List collaborators with access to this project",
)
async def list_project_shares(
    project_id: uuid.UUID,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[ProjectShareResponse]:
    project, _ = await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    stmt = (
        select(ProjectShare, User)
        .join(User, User.id == ProjectShare.shared_with_user_id)
        .where(ProjectShare.project_id == project.id)
        .order_by(ProjectShare.created_at)
    )
    rows = (await db.execute(stmt)).all()
    return [
        ProjectShareResponse(
            id=share.id,
            project_id=share.project_id,
            user_id=target.id,
            username=target.username,
            email=target.email,
            display_name=target.display_name,
            role=share.role,
            created_at=share.created_at,
        )
        for share, target in rows
    ]


@router.post(
    "/{project_id}/shares",
    response_model=ProjectShareResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Share a project with a friend by username or email",
)
async def share_project(
    project_id: uuid.UUID,
    req: ProjectShareCreate,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectShareResponse:
    if user is None:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="AUTH_REQUIRED",
            category="auth",
            message="Sign in to share projects with friends.",
            remediation="Sign in with Google, GitHub, or a magic link.",
        )
    project, _ = await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="owner",
    )
    target = await AuthService.find_user_by_identifier(db, req.identifier)
    if target is None:
        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHARE_TARGET_NOT_FOUND",
            category="validation",
            message=f"No user found matching '{req.identifier}'.",
            remediation="Ask your friend to sign in once so their username/email is registered.",
        )
    if target.id == user.id:
        raise SemanticAPIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CANNOT_SHARE_WITH_SELF",
            category="validation",
            message="You already own this project.",
            remediation="Enter a friend's username or email address.",
        )

    existing = (
        await db.execute(
            select(ProjectShare).where(
                ProjectShare.project_id == project.id,
                ProjectShare.shared_with_user_id == target.id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.role = req.role
        await db.commit()
        await db.refresh(existing)
        share = existing
    else:
        share = ProjectShare(
            id=uuid.uuid4(),
            project_id=project.id,
            shared_with_user_id=target.id,
            shared_by_user_id=user.id,
            role=req.role,
        )
        db.add(share)
        await db.commit()
        await db.refresh(share)

    return ProjectShareResponse(
        id=share.id,
        project_id=share.project_id,
        user_id=target.id,
        username=target.username,
        email=target.email,
        display_name=target.display_name,
        role=share.role,
        created_at=share.created_at,
    )


@router.delete(
    "/{project_id}/shares/{target_user_id}",
    summary="Revoke a collaborator's access to a project",
)
async def revoke_project_share(
    project_id: uuid.UUID,
    target_user_id: uuid.UUID,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> dict[str, uuid.UUID]:
    project, _ = await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="owner",
    )
    share = (
        await db.execute(
            select(ProjectShare).where(
                ProjectShare.project_id == project.id,
                ProjectShare.shared_with_user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if share is None:
        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHARE_NOT_FOUND",
            category="not_found",
            message="Collaborator share record not found.",
            remediation="Refresh the collaborator list.",
        )
    await db.delete(share)
    await db.commit()
    return {"revoked": target_user_id}


# ---------------------------------------------------------------------------
# Requirements Interview Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/interview",
    response_model=InterviewResponse,
    summary="Conduct requirements interview (fixed + adaptive questioning)",
)
@router.post(
    "/{project_id}/interview",
    response_model=InterviewResponse,
    summary="Conduct requirements interview for a specific project",
)
async def conduct_interview(
    req: InterviewRequest,
    project_id: uuid.UUID | None = None,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> InterviewResponse:
    if project_id is not None:
        await resolve_project_access(
            await planner_service.get_project(project_id, db),
            user=user,
            session_hash=session_hash,
            db=db,
            required_role="editor",
        )
    return planner_service.interview(req)


@router.post(
    "/discovery",
    response_model=InterviewResponse,
    summary="Analyze the app description like a senior system designer and return 5-15 unique gap questions",
)
async def conduct_discovery(
    req: InterviewRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    _user: User | None = Depends(get_actor_user),
    planner_service: PlannerService = Depends(get_planner_service),
) -> InterviewResponse:
    return await planner_service.discover_senior_designer(req)


# ---------------------------------------------------------------------------
# Plan Generation & Design Versioning Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/{project_id}/plan",
    response_model=DesignVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate architecture proposal via LangGraph and DeepSeek-R1",
)
async def generate_plan(
    project_id: uuid.UUID,
    req: PlanRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    try:
        return await planner_service.generate_plan(project_id, req, db)
    except GuardrailError:
        raise
    except LLMProviderError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except Exception as e:
        logger.exception("Architecture planning failed for project %s", project_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Architecture planning failed. Review the service logs and retry.",
        ) from e


@router.post(
    "/{project_id}/redesign",
    response_model=DesignVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Re-plan an affected design subgraph and create a new version",
)
async def redesign(
    project_id: uuid.UUID,
    req: RedesignRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    try:
        version, affected_node_ids = await planner_service.redesign(project_id, req, db)
    except GuardrailError:
        raise
    except LLMProviderError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        ) from e
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e
    except Exception as e:
        logger.exception("Architecture redesign failed for project %s", project_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Architecture redesign failed. Review the service logs and retry.",
        ) from e
    return version


@router.get(
    "/{project_id}/designs",
    response_model=list[DesignVersionResponse],
    summary="List all design versions for a project",
)
async def list_design_versions(
    project_id: uuid.UUID,
    user: User | None = Depends(get_optional_actor_user),
    session_hash: str | None = Depends(get_optional_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[DesignVersionResponse]:
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    return await planner_service.list_design_versions(project_id, db)


@router.get(
    "/{project_id}/designs/latest",
    response_model=DesignVersionResponse,
    summary="Get latest design version for a project",
)
async def get_latest_design_version(
    project_id: uuid.UUID,
    user: User | None = Depends(get_optional_actor_user),
    session_hash: str | None = Depends(get_optional_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    v = await planner_service.get_latest_design_version(project_id, db)
    if not v:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No design versions found for project '{project_id}'.",
        )
    return v


@router.post(
    "/{project_id}/patch",
    response_model=PatchResultResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Apply an incremental patch to the architecture without LLM regeneration",
)
async def patch_architecture(
    project_id: uuid.UUID,
    req: ArchitecturePatchRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> PatchResultResponse:
    """Applies an atomic mutation (replace, scale, connect) to the latest design."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    service = PatchService(db)
    try:
        return await service.apply_patch(project_id, req)
    except GuardrailError:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e
    except Exception as e:
        logger.exception("Architecture patch failed for project %s", project_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Architecture patch failed. Review the service logs and retry.",
        ) from e


class CostCalculationRequest(BaseModel):
    workload: WorkloadInput | None = None
    provider: CloudProvider = CloudProvider.AWS


@router.post(
    "/{project_id}/capacity",
    response_model=ArchitectureCapacityReport,
    summary="Compute mathematical workload capacity and component headroom",
)
async def get_project_capacity(
    project_id: uuid.UUID,
    workload: WorkloadInput | None = None,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ArchitectureCapacityReport:
    """Calculates peak RPS, PCU, and component safety headroom for the latest design."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    latest = await planner_service.get_latest_design_version(project_id, db)
    if not latest:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No design versions found for project '{project_id}'.",
        )
    return calculate_architecture_capacity(latest.nodes, workload)


@router.post(
    "/{project_id}/cost",
    response_model=ArchitectureCostReport,
    summary="Compute multi-cloud resource-based pricing and FinOps report",
)
async def get_project_cost(
    project_id: uuid.UUID,
    req: CostCalculationRequest | None = None,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ArchitectureCostReport:
    """Calculates multi-cloud pricing comparison, egress, and FinOps optimizations."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    latest = await planner_service.get_latest_design_version(project_id, db)
    if not latest:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No design versions found for project '{project_id}'.",
        )
    workload = req.workload if req else None
    provider = req.provider if req else CloudProvider.AWS
    return calculate_cost_report(latest.nodes, workload, provider)


@router.post(
    "/{project_id}/ask",
    response_model=AdvisorAskResponse,
    summary="Ask a context-aware RAG advisor question",
)
async def ask_project_advisor(
    project_id: uuid.UUID,
    req: AdvisorAskRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> AdvisorAskResponse:
    """Understand project context and memory, search RAG, and advise."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    try:
        return await advisor_service.ask(project_id, req, db)
    except LLMProviderError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        ) from e
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.get(
    "/{project_id}/memory",
    response_model=AdvisorMemoryResponse,
    summary="Get project architecture context summary and RAG advisor memory",
)
async def get_project_memory(
    project_id: uuid.UUID,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> AdvisorMemoryResponse:
    """Return persisted project memory entries."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="viewer",
    )
    try:
        return await advisor_service.get_memory(project_id, db)
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.delete(
    "/{project_id}/memory",
    summary="Clear persisted RAG advisor memory for a project",
)
async def clear_project_memory(
    project_id: uuid.UUID,
    user: User | None = Depends(get_actor_user),
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> dict[str, int]:
    """Delete stored advisor memory entries for a project."""
    await resolve_project_access(
        await planner_service.get_project(project_id, db),
        user=user,
        session_hash=session_hash,
        db=db,
        required_role="editor",
    )
    try:
        deleted = await advisor_service.clear_memory(project_id, db)
        return {"deleted": deleted}
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
