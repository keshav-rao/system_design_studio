"""Planner Service coordinating the LangGraph workflow, DB persistence, and projects."""

import json
import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.data.catalog_seed import SEED_COMPONENTS
from app.models.project import Project
from app.repositories import DesignRepository, ProjectRepository
from app.schemas.architecture_ir import (
    ArchitectureIR,
    ArchitectureLayer,
    ComponentResourceSpec,
    ComponentScaling,
    IRComponent,
    IRConnection,
    ProtocolType,
)
from app.schemas.guardrails import GuardrailDecision, GuardrailStage
from app.schemas.planner import (
    DesignSnapshot,
    DesignVersionResponse,
    EvidenceLink,
    InterviewRequest,
    InterviewResponse,
    PlanRequest,
    ProjectCreate,
    RedesignRequest,
)
from app.schemas.validator import (
    DesignEdge,
    DesignNode,
    DesignRequirements,
)
from app.services.catalog.catalog_service import CatalogService
from app.services.guardrails.engine import GuardrailPolicyEngine, guardrails_engine
from app.services.guardrails.exceptions import GuardrailBlockedError
from app.services.knowledge.service import KnowledgeService
from app.services.planner.graph import ArchitecturePlannerGraph
from app.services.planner.interview_service import InterviewService
from app.services.planner.platform_service import extract_choices
from app.services.planner.providers import get_llm_adapter
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.validator.validator_service import ValidatorService

logger = logging.getLogger(__name__)


class PlannerService:
    """Service facade for architecture planning and project lifecycle."""

    def __init__(
        self,
        llm_adapter: BaseLLMAdapter | None = None,
        knowledge_service: KnowledgeService | None = None,
        catalog_service: CatalogService | None = None,
        validator_service: ValidatorService | None = None,
        guardrails: GuardrailPolicyEngine | None = None,
    ) -> None:
        self.llm = llm_adapter or get_llm_adapter()
        self.knowledge = knowledge_service
        self.catalog = catalog_service
        self.validator = validator_service or ValidatorService()
        self.guardrails = guardrails or guardrails_engine
        self.interview_service = InterviewService()
        self.graph = ArchitecturePlannerGraph(
            llm_adapter=self.llm,
            knowledge_service=self.knowledge,
            catalog_service=self.catalog,
            validator_service=self.validator,
            guardrails=self.guardrails,
        )

    # -----------------------------------------------------------------------
    # Projects CRUD
    # -----------------------------------------------------------------------

    async def create_project(
        self,
        req: ProjectCreate,
        db: AsyncSession,
        session_token_hash: str | None = None,
        user_id: uuid.UUID | None = None,
    ) -> Project:
        """Create a new architecture design project."""
        name_dec = self.guardrails.check_input(req.name, stage=GuardrailStage.INPUT)
        safe_desc = req.description
        if req.description:
            desc_dec = self.guardrails.check_input(
                req.description, stage=GuardrailStage.INPUT
            )
            safe_desc = desc_dec.sanitized_text or req.description
        return await ProjectRepository(db).create(
            name_dec.sanitized_text or req.name,
            safe_desc,
            session_token_hash=session_token_hash,
            user_id=user_id,
            app_name=req.app_name,
            is_public=req.is_public,
            discovery_questions=[q.model_dump(mode="json") for q in req.discovery_questions],
            discovery_answers=[a.model_dump(mode="json") for a in req.discovery_answers],
        )

    async def list_projects(
        self,
        db: AsyncSession,
        limit: int = 50,
        offset: int = 0,
        session_token_hash: str | None = None,
        user_id: uuid.UUID | None = None,
    ) -> list[tuple[Project, int]]:
        """List projects with their design version counts."""
        return await ProjectRepository(db).list_with_version_counts(
            limit, offset, session_token_hash=session_token_hash, user_id=user_id
        )

    async def list_public_projects(
        self,
        db: AsyncSession,
        limit: int = 50,
        offset: int = 0,
    ) -> list[tuple[Project, int]]:
        """List publicly published projects for the Community Library."""
        return await ProjectRepository(db).list_public_with_version_counts(limit, offset)

    async def get_project(
        self, project_id: uuid.UUID, db: AsyncSession
    ) -> Project | None:
        """Retrieve project by ID."""
        return await ProjectRepository(db).get(project_id)

    async def _catalog_context(self, db: AsyncSession) -> list[dict[str, Any]]:
        """Use the active database catalog as the only permitted component set."""
        if not self.catalog:
            return []
        components, total = await self.catalog.get_components(db, limit=500)
        if total < len(SEED_COMPONENTS):
            # A fresh local database may have migrations applied without the
            # latest reference catalog. Seed idempotently; never clear user data.
            await self.catalog.seed_catalog(db)
            components, total = await self.catalog.get_components(db, limit=500)
        if not components:
            raise RuntimeError("The component catalog could not be initialized.")
        return [
            {
                "slug": component.slug,
                "name": component.name,
                "category": component.category,
                "layer": component.layer,
                "description": component.description,
                "protocols": component.protocols,
                "limits": component.limits,
                "failure_modes": component.failure_modes,
                "alternatives": component.alternatives,
            }
            for component in components
        ]

    # -----------------------------------------------------------------------
    # Requirements Interview
    # -----------------------------------------------------------------------

    def interview(self, req: InterviewRequest) -> InterviewResponse:
        """Run an interview iteration to capture and infer NFR requirements."""
        dec = self.guardrails.check_input(
            req.app_description, stage=GuardrailStage.REQUIREMENTS
        )
        safe_req = req.model_copy(
            update={"app_description": dec.sanitized_text or req.app_description}
        )
        return self.interview_service.process_interview(safe_req)

    def discover(self, req: InterviewRequest) -> InterviewResponse:
        """Run one step of the context-aware architecture discovery interview."""
        dec = self.guardrails.check_input(
            req.app_description, stage=GuardrailStage.REQUIREMENTS
        )
        safe_req = req.model_copy(
            update={"app_description": dec.sanitized_text or req.app_description}
        )
        return self.interview_service.process_discovery(safe_req)

    async def discover_senior_designer(self, req: InterviewRequest) -> InterviewResponse:
        """Analyze the full app description like a Senior System Designer and return 5-15 unique gap questions."""
        dec = self.guardrails.check_input(
            req.app_description, stage=GuardrailStage.REQUIREMENTS
        )
        safe_req = req.model_copy(
            update={"app_description": dec.sanitized_text or req.app_description}
        )
        return await self.interview_service.generate_senior_designer_questions(
            safe_req, llm=self.llm
        )

    # -----------------------------------------------------------------------
    # Plan Generation & Versioning via LangGraph
    # -----------------------------------------------------------------------

    async def generate_plan(
        self,
        project_id: uuid.UUID,
        req: PlanRequest,
        db: AsyncSession,
    ) -> DesignVersionResponse:
        """Execute LangGraph workflow and persist the proposal as a new version."""
        corr_id = self.guardrails.new_correlation_id()
        self.guardrails.check_rate_limit(
            f"plan:{project_id}",
            fingerprint_text=req.app_description,
            correlation_id=corr_id,
        )
        desc_dec = self.guardrails.check_input(
            req.app_description,
            stage=GuardrailStage.INPUT,
            correlation_id=corr_id,
        )
        safe_app_desc = desc_dec.sanitized_text or req.app_description
        safe_discovery_ctx = req.discovery_context
        if req.discovery_context:
            ctx_dec = self.guardrails.check_input(
                req.discovery_context,
                stage=GuardrailStage.REQUIREMENTS,
                max_chars_override=self.guardrails.policy.max_discovery_context_chars,
                correlation_id=corr_id,
            )
            safe_discovery_ctx = ctx_dec.sanitized_text or req.discovery_context

        projects = ProjectRepository(db)
        project = await projects.get(project_id)
        if not project:
            raise ValueError(f"Project with ID '{project_id}' not found.")

        final_reqs = req.requirements
        assumed_keys: set[str] = set()
        if not final_reqs and req.interview_answers:
            interview_res = self.interview_service.process_interview(
                InterviewRequest(
                    app_description=safe_app_desc,
                    answers=req.interview_answers,
                )
            )
            final_reqs = interview_res.inferred_requirements
            answered = {a.question_id for a in req.interview_answers}
            assumed_keys = set(final_reqs.model_dump()) - answered
        elif not final_reqs:
            assumed_keys = set(DesignRequirements.model_fields)

        final_reqs = final_reqs or DesignRequirements()
        platform_choices = extract_choices(
            {a.question_id: a.answer for a in req.interview_answers}
        )
        project.description = safe_app_desc
        # Persist the reviewed specification before any model call so every
        # workflow stage starts from the same durable project state.
        await projects.upsert_requirements(
            project_id,
            {
                **final_reqs.model_dump(),
                "functional_requirements": [
                    item.model_dump(mode="json")
                    for item in req.functional_requirements
                ],
                "discovery_context": safe_discovery_ctx,
                "platform_choices": platform_choices,
            },
            assumed_keys,
        )

        catalog_context = await self._catalog_context(db)
        await projects.set_status(project, "planning")
        try:
            async with self.guardrails.resource_guard.acquire_generation_slot(
                correlation_id=corr_id
            ):
                state = await self.graph.plan(
                    app_description=safe_app_desc,
                    requirements=final_reqs,
                    planning_context=safe_discovery_ctx or "",
                    project_id=project_id,
                    catalog_context=catalog_context,
                    functional_requirements=req.functional_requirements,
                    platform_choices=platform_choices,
                    correlation_id=corr_id,
                )
            if state.get("guardrail_blocked") and state.get("guardrail_decision"):
                raise GuardrailBlockedError(
                    GuardrailDecision.model_validate(state["guardrail_decision"])
                )
            proposal_data: dict[str, Any] = state.get("proposal") or {}
            if not proposal_data:
                raise RuntimeError(
                    f"Architecture generation failed: {state.get('error_message')}"
                )

            snapshot = DesignSnapshot.model_validate(
                {
                    **proposal_data,
                    "title": proposal_data.get("title") or "",
                    "validation_issues": state.get("validation_issues", []),
                    "architecture_ir": state.get("architecture_ir"),
                    "adrs": state.get("adrs"),
                    "guardrail_report": state.get("guardrail_report"),
                }
            )
            self._link_node_evidence(snapshot)
            designs = DesignRepository(db)
            latest = await designs.latest(project_id)
            design = await designs.create(
                project_id,
                snapshot,
                parent_version=latest.version if latest else None,
                creator="planner",
            )
        except Exception:
            await db.rollback()
            await projects.set_status(project, "interviewing")
            raise

        await projects.set_status(project, "designed")
        res = DesignRepository.to_response(design)
        if snapshot.guardrail_report is not None:
            res.guardrail_report = snapshot.guardrail_report
        return res

    async def redesign(
        self,
        project_id: uuid.UUID,
        req: RedesignRequest,
        db: AsyncSession,
    ) -> tuple[DesignVersionResponse, list[str]]:
        """Re-plan an affected subgraph and persist it as a new version."""
        corr_id = self.guardrails.new_correlation_id()
        self.guardrails.check_rate_limit(
            f"redesign:{project_id}",
            fingerprint_text=req.change_description,
            correlation_id=corr_id,
        )
        change_dec = self.guardrails.check_input(
            req.change_description,
            stage=GuardrailStage.INPUT,
            correlation_id=corr_id,
        )
        safe_change_desc = change_dec.sanitized_text or req.change_description

        designs = DesignRepository(db)
        previous_design = await designs.latest(project_id)
        if previous_design is None:
            raise LookupError(f"No design versions found for project '{project_id}'.")
        previous = DesignRepository.to_snapshot(previous_design)
        previous_edges = [e.model_dump() for e in previous.edges]

        old_requirements = previous.requirements
        previous_ir = (
            ArchitectureIR.model_validate(previous.architecture_ir)
            if previous.architecture_ir
            else None
        )
        functional_requirements = (
            previous_ir.functional_requirements if previous_ir else []
        )
        old_requirement_values = old_requirements.model_dump()
        new_requirements = req.requirements or old_requirements
        changed_requirements = {
            key
            for key, value in new_requirements.model_dump().items()
            if value != old_requirement_values.get(key)
        }
        old_nodes = previous.nodes
        nodes_by_id = {node.id: node for node in old_nodes}
        unknown_ids = set(req.affected_node_ids) - nodes_by_id.keys()
        if unknown_ids:
            raise ValueError(
                f"Unknown affected node IDs: {', '.join(sorted(unknown_ids))}"
            )

        seeds = set(req.affected_node_ids)
        seeds.update(
            self._nodes_affected_by_change(
                old_nodes, changed_requirements, safe_change_desc
            )
        )
        if not seeds:
            raise ValueError(
                "Could not determine affected components. Select one or more nodes "
                "or describe a supported requirement/component change."
            )

        scope_ids = set(seeds)
        for edge in previous_edges:
            if edge["source_id"] in seeds:
                scope_ids.add(edge["target_id"])
            if edge["target_id"] in seeds:
                scope_ids.add(edge["source_id"])
        scoped_nodes = [node.model_dump() for node in old_nodes if node.id in scope_ids]
        context = (
            "ITERATIVE REDESIGN: Re-plan only the affected subgraph. "
            "Keep these existing node IDs stable for all retained components and "
            "do not redesign components outside the supplied scope. Return only "
            "the changed subgraph in nodes/edges; include the stable IDs of every "
            "affected node. Preserve connections to unchanged boundary nodes.\n"
            f"Change requested: {safe_change_desc}\n"
            f"Affected node IDs: {sorted(seeds)}\n"
            f"Subgraph context (includes neighboring boundary nodes): "
            f"{json.dumps(scoped_nodes)}\n"
            f"Existing design summary: {previous.summary}"
        )
        stored = await ProjectRepository(db).list_requirements(project_id)
        platform_choices = next(
            (r.value for r in stored if r.key == "platform_choices"), None
        )
        async with self.guardrails.resource_guard.acquire_generation_slot(
            correlation_id=corr_id
        ):
            state = await self.graph.plan(
                platform_choices=platform_choices or {},
                app_description=(
                    f"{previous.title}. Focused redesign request: {safe_change_desc}"
                ),
                requirements=new_requirements,
                planning_context=context,
                project_id=project_id,
                catalog_context=await self._catalog_context(db),
                functional_requirements=functional_requirements,
            )
        if state.get("guardrail_blocked") and state.get("guardrail_decision"):
            raise GuardrailBlockedError(
                GuardrailDecision.model_validate(state["guardrail_decision"])
            )
        proposal_data: dict[str, Any] = state.get("proposal") or {}
        if not proposal_data:
            raise RuntimeError(
                f"Architecture redesign failed: {state.get('error_message')}"
            )

        proposed_nodes = [
            DesignNode.model_validate(node) for node in proposal_data.get("nodes", [])
        ]
        proposed_edges = proposal_data.get("edges", [])
        proposed_ids = {node.id for node in proposed_nodes}
        if not seeds.issubset(proposed_ids):
            missing_ids = sorted(seeds - proposed_ids)
            raise RuntimeError(
                "Planner did not preserve affected node IDs: " + ", ".join(missing_ids)
            )

        merged_node_ids = set(nodes_by_id) | {
            node.id
            for node in proposed_nodes
            if node.id in seeds
            or (
                node.id not in nodes_by_id
                and any(
                    (edge["source_id"] == node.id and edge["target_id"] in seeds)
                    or (edge["target_id"] == node.id and edge["source_id"] in seeds)
                    for edge in proposed_edges
                )
            )
        }
        new_nodes = [
            node
            for node in proposed_nodes
            if (node.id in merged_node_ids and node.id not in nodes_by_id)
            or node.id in seeds
        ]
        merged_nodes = [
            node.model_dump() for node in old_nodes if node.id not in seeds
        ] + [node.model_dump() for node in new_nodes]
        retained_edges = [
            edge
            for edge in previous_edges
            if edge["source_id"] not in seeds and edge["target_id"] not in seeds
        ]
        new_edges = [
            edge
            for edge in proposed_edges
            if edge["source_id"] in merged_node_ids
            and edge["target_id"] in merged_node_ids
            and (edge["source_id"] in seeds or edge["target_id"] in seeds)
        ]
        merged_edges = self._unique_edges(retained_edges + new_edges)
        next_version = previous_design.version + 1
        proposed_ir = (
            ArchitectureIR.model_validate(state["architecture_ir"])
            if state.get("architecture_ir")
            else None
        )
        merged_ir = self._merge_redesign_ir(
            project_id=project_id,
            title=previous.title,
            summary=(
                f"{previous.summary}\n\nRedesign v{next_version}: "
                f"{proposal_data.get('summary', previous.summary)}"
            ),
            requirements=new_requirements,
            nodes=[DesignNode.model_validate(node) for node in merged_nodes],
            edges=[DesignEdge.model_validate(edge) for edge in merged_edges],
            previous_ir=previous_ir,
            proposed_ir=proposed_ir,
            changed_ids=seeds,
        )
        validation = self.validator.validate(merged_ir.as_design_document())
        arch_decision = self.guardrails.validate_architecture(
            merged_ir.as_design_document(),
            title=merged_ir.title,
            summary=merged_ir.summary,
            architecture_ir=merged_ir,
            correlation_id=corr_id,
        )
        if not arch_decision.allowed:
            raise GuardrailBlockedError(arch_decision)
        snapshot = DesignSnapshot(
            title=previous.title,
            summary=(
                f"{previous.summary}\n\n"
                f"Redesign v{next_version}: "
                f"{proposal_data.get('summary', previous.summary)}"
            ),
            requirements=new_requirements,
            nodes=[DesignNode.model_validate(n) for n in merged_nodes],
            edges=[DesignEdge.model_validate(e) for e in merged_edges],
            assumptions=list(
                dict.fromkeys(
                    previous.assumptions + proposal_data.get("assumptions", [])
                )
            ),
            evidence_links=self._merge_records(
                [e.model_dump() for e in previous.evidence_links],
                proposal_data.get("evidence_links", []),
            ),
            alternatives_considered=self._merge_records(
                [a.model_dump() for a in previous.alternatives_considered],
                proposal_data.get("alternatives_considered", []),
            ),
            unaddressed_requirements=proposal_data.get(
                "unaddressed_requirements", previous.unaddressed_requirements
            ),
            open_questions=proposal_data.get("open_questions", previous.open_questions),
            validation_issues=validation.issues,
            architecture_ir=merged_ir.model_dump(mode="json"),
            adrs=merged_ir.adrs,
            guardrail_report=state.get("guardrail_report"),
        )
        self._link_node_evidence(snapshot)
        await ProjectRepository(db).upsert_requirements(
            project_id, new_requirements.model_dump(), set()
        )
        design = await designs.create(
            project_id,
            snapshot,
            parent_version=previous_design.version,
            creator="planner",
        )
        resp = DesignRepository.to_response(design, sorted(seeds))
        if snapshot.guardrail_report is not None:
            resp.guardrail_report = snapshot.guardrail_report
        return resp, sorted(seeds)

    @staticmethod
    def _merge_redesign_ir(
        *,
        project_id: uuid.UUID,
        title: str,
        summary: str,
        requirements: DesignRequirements,
        nodes: list[DesignNode],
        edges: list[DesignEdge],
        previous_ir: ArchitectureIR | None,
        proposed_ir: ArchitectureIR | None,
        changed_ids: set[str],
    ) -> ArchitectureIR:
        """Merge changed nodes into a complete, versioned canonical IR."""
        prior_components = {
            component.id: component
            for component in (previous_ir.components if previous_ir else [])
        }
        proposed_components = {
            component.id: component
            for component in (proposed_ir.components if proposed_ir else [])
        }
        merged_components: list[IRComponent] = []
        layout: dict[str, dict[str, float]] = {}
        for node in nodes:
            if node.id in changed_ids:
                component = proposed_components.get(node.id) or prior_components.get(
                    node.id
                )
            else:
                component = prior_components.get(node.id) or proposed_components.get(
                    node.id
                )
            if component is None:
                layer = (
                    ArchitectureLayer(node.layer)
                    if node.layer in ArchitectureLayer._value2member_map_
                    else ArchitectureLayer.COMPUTE
                )
                limits = node.limits or {}
                component = IRComponent(
                    id=node.id,
                    catalog_slug=node.slug,
                    category=node.category,
                    name=node.label or node.slug,
                    layer=layer,
                    purpose=node.rationale or "System component",
                    scaling=ComponentScaling(current_replicas=node.replicas),
                    resources=ComponentResourceSpec(
                        vcpu=float(limits.get("vcpu") or 1.0),
                        ram_gb=float(limits.get("ram_gb") or 2.0),
                        storage_gb=float(limits.get("storage_gb") or 10.0),
                    ),
                    operational_limits=limits,
                    configuration=node.config,
                    evidence_ids=node.evidence_ids,
                    assumptions=node.assumptions,
                    alternatives_considered=node.alternatives,
                )
            else:
                component = component.model_copy(deep=True)
            component.evidence_ids = list(node.evidence_ids)
            component.assumptions = list(node.assumptions)
            merged_components.append(component)
            if node.position:
                layout[node.id] = node.position

        prior_connections = previous_ir.connections if previous_ir else []
        proposed_connections = proposed_ir.connections if proposed_ir else []
        merged_connections: list[IRConnection] = []
        for index, edge in enumerate(edges):
            try:
                protocol = ProtocolType(edge.protocol or ProtocolType.HTTP_REST.value)
            except ValueError:
                protocol = ProtocolType.HTTP_REST
            existing = next(
                (
                    connection
                    for connection in proposed_connections + prior_connections
                    if connection.source_id == edge.source_id
                    and connection.target_id == edge.target_id
                ),
                None,
            )
            if existing:
                connection = existing.model_copy(deep=True)
                connection.protocol = protocol
                if edge.label:
                    connection.payload_description = edge.label
            else:
                connection = IRConnection(
                    id=f"conn-{edge.source_id}-to-{edge.target_id}-{index + 1}",
                    source_id=edge.source_id,
                    target_id=edge.target_id,
                    protocol=protocol,
                    payload_description=edge.label or "Data flow",
                )
            merged_connections.append(connection)

        adrs_by_id: dict[str, dict[str, Any]] = {}
        for record in [
            *(previous_ir.adrs if previous_ir else []),
            *(proposed_ir.adrs if proposed_ir else []),
        ]:
            adrs_by_id[str(record.get("id") or record)] = record

        return ArchitectureIR(
            schema_version=(
                proposed_ir.schema_version
                if proposed_ir
                else previous_ir.schema_version
                if previous_ir
                else "2.0.0"
            ),
            project_id=project_id,
            architecture_id=(
                previous_ir.architecture_id if previous_ir else uuid.uuid4()
            ),
            version=(previous_ir.version + 1) if previous_ir else 1,
            parent_version=previous_ir.version if previous_ir else None,
            title=title,
            summary=summary,
            boundaries=(
                previous_ir.boundaries
                if previous_ir
                else proposed_ir.boundaries
                if proposed_ir
                else []
            ),
            components=merged_components,
            connections=merged_connections,
            requirements=requirements,
            functional_requirements=(
                previous_ir.functional_requirements
                if previous_ir
                else proposed_ir.functional_requirements
                if proposed_ir
                else []
            ),
            domain_entities=(
                proposed_ir.domain_entities
                if proposed_ir and proposed_ir.domain_entities
                else previous_ir.domain_entities
                if previous_ir
                else []
            ),
            adrs=list(adrs_by_id.values()),
            layout_metadata=layout,
        )

    @staticmethod
    def _nodes_affected_by_change(
        nodes: list[DesignNode],
        changed_requirements: set[str],
        description: str,
    ) -> set[str]:
        """Map changed NFRs and common component terms to relevant catalog nodes."""
        category_groups: list[set[str]] = []
        if changed_requirements.intersection({"expected_users", "expected_qps"}):
            category_groups.append(
                {"compute", "cache", "database", "queue", "streaming", "gateway"}
            )
        if "availability_target" in changed_requirements:
            category_groups.append(
                {"compute", "cache", "database", "queue", "streaming", "gateway"}
            )
        if "data_durability_required" in changed_requirements:
            category_groups.append({"database", "storage"})
        if "regions" in changed_requirements:
            category_groups.append({node.category for node in nodes})

        terms_by_category = {
            "database": {"database", "db", "postgres", "postgresql", "sql", "mongo"},
            "storage": {"storage", "object", "s3", "durability"},
            "cache": {"cache", "redis"},
            "queue": {"queue", "rabbitmq", "async", "broker"},
            "streaming": {"stream", "kafka", "event"},
            "compute": {"compute", "service", "application", "api", "users", "traffic"},
            "gateway": {"gateway", "proxy", "ingress"},
        }
        words = set(description.lower().replace("-", " ").replace("_", " ").split())
        inferred_categories = {
            category
            for category, terms in terms_by_category.items()
            if words.intersection(terms)
        }
        if words.intersection({"region", "regions", "global", "geography"}):
            inferred_categories.update(node.category for node in nodes)
        category_groups.extend([{category} for category in inferred_categories])
        return {
            node.id
            for node in nodes
            if any(node.category in categories for categories in category_groups)
        }

    @staticmethod
    def _unique_edges(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
        unique: dict[tuple[str, str, str | None], dict[str, Any]] = {}
        for edge in edges:
            key = (edge["source_id"], edge["target_id"], edge.get("protocol"))
            unique[key] = edge
        return list(unique.values())

    @staticmethod
    def _merge_records(
        existing: list[dict[str, Any]], updated: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for record in existing + updated:
            key = str(
                record.get("id")
                or record.get("chunk_id")
                or record.get("source_id")
                or record.get("component_slug")
                or record
            )
            merged[key] = record
        return list(merged.values())

    @staticmethod
    def _link_node_evidence(snapshot: DesignSnapshot) -> None:
        """Give evidence stable IDs and attribute it to the nodes it mentions."""
        for idx, link in enumerate(snapshot.evidence_links):
            if not link.id:
                link.id = link.chunk_id or f"ev{idx + 1}"
        known = {link.id for link in snapshot.evidence_links}
        for node in snapshot.nodes:
            node.evidence_ids = [e for e in node.evidence_ids if e in known]
            if node.evidence_ids:
                continue
            terms = {
                t
                for t in (
                    node.slug.lower().replace("_", "-").split("-")
                    + [node.category.lower()]
                )
                if len(t) > 2
            }
            node.evidence_ids = [
                link.id
                for link in snapshot.evidence_links
                if link.id and _mentions_any(link, terms)
            ]
        if snapshot.architecture_ir:
            evidence_by_node = {node.id: node.evidence_ids for node in snapshot.nodes}
            for component in snapshot.architecture_ir.get("components", []):
                component["evidence_ids"] = evidence_by_node.get(
                    component.get("id"), []
                )

    async def list_design_versions(
        self, project_id: uuid.UUID, db: AsyncSession
    ) -> list[DesignVersionResponse]:
        """List all historical design versions for a project, newest first."""
        designs = await DesignRepository(db).list_for_project(project_id)
        return [DesignRepository.to_response(d) for d in designs]

    async def get_latest_design_version(
        self, project_id: uuid.UUID, db: AsyncSession
    ) -> DesignVersionResponse | None:
        """Get latest design version for a project."""
        design = await DesignRepository(db).latest(project_id)
        return DesignRepository.to_response(design) if design else None


def _mentions_any(link: EvidenceLink, terms: set[str]) -> bool:
    haystack = " ".join(
        [link.source_title, link.section_path or "", link.snippet]
    ).lower()
    return any(term in haystack for term in terms)
