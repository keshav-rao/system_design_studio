"""REST API router for Projects, Requirements Interview, and Planner."""

import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    enforce_ip_rate_limit,
    get_demo_session_hash,
    verify_project_access,
)
from app.models.project import Project
from app.repositories import ProjectRepository
from app.repositories.canvas_repository import CanvasRepository
from app.schemas.advisor import (
    AdvisorAskRequest,
    AdvisorAskResponse,
    AdvisorMemoryResponse,
)
from app.schemas.capacity import ArchitectureCapacityReport, WorkloadInput
from app.schemas.cost import ArchitectureCostReport, CloudProvider
from app.schemas.patch import ArchitecturePatchRequest, PatchResultResponse
from app.schemas.planner import (
    DesignVersionResponse,
    InterviewRequest,
    InterviewResponse,
    PlanRequest,
    ProjectCreate,
    ProjectResponse,
    RedesignRequest,
)
from app.services.architecture.patch_service import PatchService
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
    project: Project, versions_count: int, canvas_saved_at: datetime | None = None
) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        versions_count=versions_count,
        has_canvas=canvas_saved_at is not None,
        canvas_saved_at=canvas_saved_at,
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectResponse:
    project = await planner_service.create_project(
        req, db, session_token_hash=session_hash
    )
    return _project_response(project, 0)


@router.get(
    "",
    response_model=list[ProjectResponse],
    summary="List all system design projects",
)
async def list_projects(
    limit: int = 50,
    offset: int = 0,
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[ProjectResponse]:
    rows = await planner_service.list_projects(
        db, limit=limit, offset=offset, session_token_hash=session_hash
    )
    saved = await CanvasRepository(db).saved_at([p.id for p, _ in rows])
    return [_project_response(p, count, saved.get(p.id)) for p, count in rows]


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get project details by ID",
)
async def get_project(
    project_id: uuid.UUID,
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ProjectResponse:
    project = verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
    )
    count = await ProjectRepository(db).count_versions(project.id)
    saved = await CanvasRepository(db).saved_at([project.id])
    return _project_response(project, count, saved.get(project.id))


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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> InterviewResponse:
    if project_id is not None:
        verify_project_access(
            await planner_service.get_project(project_id, db), session_hash
        )
    return planner_service.interview(req)


@router.post(
    "/discovery",
    response_model=InterviewResponse,
    summary="Select the next relevant architecture discovery question",
)
async def conduct_discovery(
    req: InterviewRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    planner_service: PlannerService = Depends(get_planner_service),
) -> InterviewResponse:
    return planner_service.discover(req)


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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> list[DesignVersionResponse]:
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
    )
    return await planner_service.list_design_versions(project_id, db)


@router.get(
    "/{project_id}/designs/latest",
    response_model=DesignVersionResponse,
    summary="Get latest design version for a project",
)
async def get_latest_design_version(
    project_id: uuid.UUID,
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> DesignVersionResponse:
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> PatchResultResponse:
    """Applies an atomic mutation (replace, scale, connect) to the latest design."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ArchitectureCapacityReport:
    """Calculates peak RPS, PCU, and component safety headroom for the latest design."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
) -> ArchitectureCostReport:
    """Calculates multi-cloud pricing comparison, egress, and FinOps optimizations."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> AdvisorAskResponse:
    """Understand project context and memory, search RAG, and advise."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> AdvisorMemoryResponse:
    """Return persisted project memory entries."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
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
    session_hash: str | None = Depends(get_demo_session_hash),
    db: AsyncSession = Depends(get_db),
    planner_service: PlannerService = Depends(get_planner_service),
    advisor_service: ArchitectureAdvisorService = Depends(get_advisor_service),
) -> dict[str, int]:
    """Delete stored advisor memory entries for a project."""
    verify_project_access(
        await planner_service.get_project(project_id, db), session_hash
    )
    try:
        deleted = await advisor_service.clear_memory(project_id, db)
        return {"deleted": deleted}
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
