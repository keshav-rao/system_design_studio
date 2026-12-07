"""LangGraph-driven planning workflow for DeepSeek-R1-Distill-Qwen-32B.

Orchestrates:
1. Evidence Retrieval (RAG from Qdrant)
2. Catalog Grounding (Component specs and limits)
3. Architecture Proposal Generation (DeepSeek-R1)
4. Schema Validation & Reflection Retry Loop (up to 2 retries)
5. Deterministic Validation (Pure rule checking)
"""

import json
import logging
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.schemas.architecture_ir import (
    ArchitectureIR,
    ArchitectureLayer,
    ComponentResourceSpec,
    ComponentScaling,
    FunctionalRequirement,
    IRComponent,
    IRConnection,
    ProtocolType,
)
from app.schemas.knowledge import SearchQuery
from app.schemas.planner import ArchitectureProposal, EvidenceLink
from app.schemas.validator import DesignRequirements
from app.services.catalog.catalog_service import CatalogService
from app.services.intelligence.adr_service import ADRService
from app.services.knowledge.service import KnowledgeService
from app.services.planner.platform_service import apply_choices
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.validator.validator_service import ValidatorService

logger = logging.getLogger(__name__)


class PlannerState(TypedDict, total=False):
    """Execution state passed through the LangGraph pipeline."""

    app_description: str
    planning_context: str
    project_id: str
    catalog_slugs: list[str]
    functional_requirements: list[dict[str, Any]]
    requirements: dict[str, Any]
    retrieved_evidence: list[dict[str, Any]]
    catalog_context: list[str]
    platform_choices: dict[str, str]
    raw_llm_output: str | None
    proposal: dict[str, Any] | None
    architecture_ir: dict[str, Any] | None
    adrs: list[dict[str, Any]] | None
    validation_issues: list[dict[str, Any]]
    is_valid: bool
    retry_count: int
    max_retries: int
    error_message: str | None


class ArchitecturePlannerGraph:
    """Compiles and executes the LangGraph architecture generation workflow."""

    def __init__(
        self,
        llm_adapter: BaseLLMAdapter,
        knowledge_service: KnowledgeService | None = None,
        catalog_service: CatalogService | None = None,
        validator_service: ValidatorService | None = None,
    ) -> None:
        self.llm = llm_adapter
        self.knowledge = knowledge_service
        self.catalog = catalog_service
        self.validator = validator_service or ValidatorService()
        self.adr_service = ADRService()
        self.workflow = self._build_graph()

    def _build_graph(self) -> Any:
        workflow = StateGraph(PlannerState)

        # Register nodes
        workflow.add_node("retrieve_evidence", self._retrieve_evidence_node)
        workflow.add_node("ground_catalog", self._ground_catalog_node)
        workflow.add_node("generate_proposal", self._generate_proposal_node)
        workflow.add_node("parse_and_validate", self._parse_and_validate_node)
        workflow.add_node("reflect_and_retry", self._reflect_and_retry_node)
        workflow.add_node("run_deterministic_validator", self._run_validator_node)
        workflow.add_node("compile_canonical_ir", self._compile_canonical_ir_node)

        # Set entry point
        workflow.set_entry_point("retrieve_evidence")

        # Linear flow to generation
        workflow.add_edge("retrieve_evidence", "ground_catalog")
        workflow.add_edge("ground_catalog", "generate_proposal")
        workflow.add_edge("generate_proposal", "parse_and_validate")

        # Conditional branch on schema validity
        workflow.add_conditional_edges(
            "parse_and_validate",
            self._check_schema_decision,
            {
                "valid": "compile_canonical_ir",
                "retry": "reflect_and_retry",
                "failed": END,
            },
        )

        workflow.add_edge("reflect_and_retry", "generate_proposal")
        workflow.add_edge("compile_canonical_ir", "run_deterministic_validator")
        workflow.add_edge("run_deterministic_validator", END)

        return workflow.compile()

    # -----------------------------------------------------------------------
    # Graph Nodes
    # -----------------------------------------------------------------------

    async def _retrieve_evidence_node(self, state: PlannerState) -> dict[str, Any]:
        """Query Qdrant for multi-aspect evidence chunks (architecture + scaling)."""
        app_desc = state.get("app_description", "")
        requirements = state.get("requirements", {})
        evidence_list: list[dict[str, Any]] = []

        if self.knowledge:
            queries = [
                f"{app_desc}\nArchitecture requirements: {json.dumps(requirements)}",
                (
                    f"{app_desc} caching strategy database horizontal vertical "
                    "scaling load balancing"
                ),
            ]
            seen_ids: set[str] = set()
            for q in queries:
                try:
                    search_res = await self.knowledge.search(
                        SearchQuery(
                            query=q,
                            limit=4,
                            use_reranker=True,
                        )
                    )
                    for item in search_res.results:
                        if item.chunk_id in seen_ids:
                            continue
                        seen_ids.add(item.chunk_id)
                        link = EvidenceLink(
                            id=item.chunk_id,
                            chunk_id=item.chunk_id,
                            source_id=str(item.source_id) if item.source_id else None,
                            source_title=item.title,
                            collection=(
                                item.collection.value
                                if hasattr(item.collection, "value")
                                else str(item.collection)
                            ),
                            section_path=item.section_path,
                            snippet=(
                                item.text[:280]
                                + ("..." if len(item.text) > 280 else "")
                            ),
                            relevance_score=float(round(item.score, 3)),
                        )
                        evidence_list.append(link.model_dump())
                except Exception as e:
                    logger.warning("RAG retrieval failed gracefully: %s", e)

        return {"retrieved_evidence": evidence_list[:8]}

    async def _ground_catalog_node(self, state: PlannerState) -> dict[str, Any]:
        """Fetch catalog components to ground the prompt."""
        return {"catalog_context": state.get("catalog_context", [])}

    async def _generate_proposal_node(self, state: PlannerState) -> dict[str, Any]:
        """Prompt DeepSeek-R1-Distill-Qwen-32B for ArchitectureProposal JSON."""
        app_desc = state.get("app_description", "")
        reqs = state.get("requirements", {})
        evidence = state.get("retrieved_evidence", [])
        catalog = state.get("catalog_context", [])
        error_msg = state.get("error_message")
        planning_context = state.get("planning_context")

        system_prompt = (
            "You are a Principal Cloud Architect using System Design Studio. "
            "You MUST output ONLY a valid JSON object representing an "
            "ArchitectureProposal. Use only catalog slugs provided. Cite only "
            "the supplied evidence IDs in node evidence_ids; never invent IDs. "
            "Include domain_entities for the main concepts and their relationships. "
            "Do not include conversational preamble or markdown codeblocks."
        )

        prompt_lines = [
            f"Design an architecture for the following system: {app_desc}",
            f"Non-Functional Requirements: {json.dumps(reqs)}",
            "Functional requirements: "
            + json.dumps(state.get("functional_requirements", [])),
        ]
        if planning_context:
            prompt_lines.extend(["", planning_context])
        prompt_lines.append("Grounding Evidence from Knowledge Base:")
        for ev in evidence:
            prompt_lines.append(
                f"- evidence_id={ev.get('id')} [{ev.get('source_title')}]: "
                f"{ev.get('snippet')}"
            )

        prompt_lines.append("\nAllowed Component Catalog Building Blocks:")
        for c in catalog:
            prompt_lines.append(f"- {c}")

        if error_msg:
            prompt_lines.append(
                f"\nIMPORTANT CORRECTION: Your previous output failed schema validation"
                f" with error: {error_msg}. Ensure all required fields (title, summary,"
                " nodes, edges, requirements, assumptions) are provided and nodes match"
                " catalog slugs."
            )

        prompt = "\n".join(prompt_lines)
        raw_output = await self.llm.generate(prompt=prompt, system_prompt=system_prompt)

        return {"raw_llm_output": raw_output}

    async def _parse_and_validate_node(self, state: PlannerState) -> dict[str, Any]:
        """Parse JSON output from LLM into Pydantic model."""
        raw_text = state.get("raw_llm_output", "") or ""
        retry_count = state.get("retry_count", 0)

        try:
            parsed_json = json.loads(raw_text)
            parsed_json["functional_requirements"] = state.get(
                "functional_requirements", []
            )
            proposal = ArchitectureProposal.model_validate(parsed_json)
            # Requirements are the reviewed project inputs. Generation may
            # propose a design, but it cannot silently rewrite those inputs.
            proposal.requirements = DesignRequirements.model_validate(
                state.get("requirements", {})
            )
            proposal.functional_requirements = [
                FunctionalRequirement.model_validate(item)
                for item in state.get("functional_requirements", [])
            ]
            # Before catalog grounding, so limits come from the chosen products.
            apply_choices(proposal, state.get("platform_choices", {}))
            allowed_slugs = set(state.get("catalog_slugs", []))
            unknown_slugs = {node.slug for node in proposal.nodes} - allowed_slugs
            if allowed_slugs and unknown_slugs:
                raise ValueError(
                    "Unknown component catalog slugs: "
                    + ", ".join(sorted(unknown_slugs))
                )
            catalog_by_slug = {
                item["slug"]: item
                for item in (
                    json.loads(entry) for entry in state.get("catalog_context", [])
                )
            }
            valid_evidence_ids = {
                str(item.get("id"))
                for item in state.get("retrieved_evidence", [])
                if item.get("id")
            }
            for node in proposal.nodes:
                catalog_entry = catalog_by_slug.get(node.slug)
                if catalog_entry:
                    node.category = catalog_entry["category"]
                    node.layer = catalog_entry["layer"]
                    node.protocols = list(catalog_entry.get("protocols") or [])
                    node.limits = dict(catalog_entry.get("limits") or {})
                # Retain citations only when they came from this run's
                # retrieval results; canned/mock output must not invent sources.
                node.evidence_ids = [
                    evidence_id
                    for evidence_id in (node.evidence_ids or [])
                    if evidence_id in valid_evidence_ids
                ]
            proposal.evidence_links = [
                EvidenceLink.model_validate(item)
                for item in state.get("retrieved_evidence", [])
            ]
            return {
                "proposal": proposal.model_dump(),
                "error_message": None,
            }
        except Exception as e:
            logger.warning(
                "ArchitectureProposal validation error on attempt %d: %s",
                retry_count + 1,
                e,
            )
            return {
                "proposal": None,
                "error_message": str(e),
                "retry_count": retry_count + 1,
            }

    def _check_schema_decision(self, state: PlannerState) -> str:
        """Route to validator, retry loop, or failure."""
        if state.get("proposal") is not None:
            return "valid"
        if state.get("retry_count", 0) <= state.get("max_retries", 2):
            return "retry"
        return "failed"

    async def _reflect_and_retry_node(self, state: PlannerState) -> dict[str, Any]:
        """Log retry attempt for LLM self-correction."""
        logger.info(
            "Retrying architecture generation (Attempt %d/%d). Error: %s",
            state.get("retry_count", 1),
            state.get("max_retries", 2),
            state.get("error_message"),
        )
        return {}

    async def _run_validator_node(self, state: PlannerState) -> dict[str, Any]:
        """Execute deterministic validator rules over the proposal."""
        ir_data = state.get("architecture_ir")
        if not ir_data:
            return {"validation_issues": [], "is_valid": False}

        ir = ArchitectureIR.model_validate(ir_data)
        doc = ir.as_design_document()
        val_result = self.validator.validate(doc)

        issues_data = [i.model_dump() for i in val_result.issues]
        return {
            "validation_issues": issues_data,
            "is_valid": val_result.valid,
        }

    async def _compile_canonical_ir_node(self, state: PlannerState) -> dict[str, Any]:
        """Synthesizes ADRs and compiles the canonical ArchitectureIR graph."""
        prop_data = state.get("proposal")
        if not prop_data:
            return {}

        proposal = ArchitectureProposal.model_validate(prop_data)

        # Build IR components from proposal.nodes
        components: list[IRComponent] = []
        layout: dict[str, dict[str, float]] = {}
        for node in proposal.nodes:
            layer_val = node.layer.lower()
            if layer_val not in ArchitectureLayer._value2member_map_:
                layer_val = "compute"
            comp = IRComponent(
                id=node.id,
                catalog_slug=node.slug,
                category=node.category,
                name=node.label or node.slug,
                layer=ArchitectureLayer(layer_val),
                purpose=node.rationale or "System component",
                scaling=ComponentScaling(current_replicas=node.replicas),
                resources=ComponentResourceSpec(
                    vcpu=float(node.limits.get("vcpu", 1.0)),
                    ram_gb=float(node.limits.get("ram_gb", 2.0)),
                    storage_gb=float(node.limits.get("storage_gb", 10.0)),
                ),
                configuration=dict(node.config or {}),
                operational_limits=dict(node.limits or {}),
                requirement_ids=[],
                evidence_ids=list(node.evidence_ids or []),
                assumptions=list(node.assumptions or []),
                alternatives_considered=list(node.alternatives or []),
            )
            components.append(comp)
            if node.position:
                layout[node.id] = node.position

        # Build IR connections from proposal.edges
        connections: list[IRConnection] = []
        for edge_index, edge in enumerate(proposal.edges):
            protocol_value = edge.protocol or ProtocolType.HTTP_REST.value
            try:
                protocol = ProtocolType(protocol_value)
            except ValueError:
                protocol = ProtocolType.HTTP_REST
            conn = IRConnection(
                id=f"conn-{edge.source_id}-to-{edge.target_id}-{edge_index + 1}",
                source_id=edge.source_id,
                target_id=edge.target_id,
                protocol=protocol,
                payload_description=edge.label or "Data flow",
            )
            connections.append(conn)

        ir = ArchitectureIR(
            project_id=uuid.UUID(state.get("project_id", str(uuid.UUID(int=0)))),
            title=proposal.title,
            summary=proposal.summary,
            components=components,
            connections=connections,
            requirements=proposal.requirements,
            functional_requirements=proposal.functional_requirements,
            domain_entities=proposal.domain_entities,
            layout_metadata=layout,
        )

        # Synthesize ADRs using ADRService
        evidence_objs = [
            EvidenceLink.model_validate(e) for e in state.get("retrieved_evidence", [])
        ]
        adrs = self.adr_service.generate_adrs_for_architecture(
            ir, evidence_pool=evidence_objs
        )
        serialized_adrs = [a.model_dump(mode="json") for a in adrs]
        ir.adrs = serialized_adrs

        return {
            "architecture_ir": ir.model_dump(mode="json"),
            "adrs": serialized_adrs,
        }

    # -----------------------------------------------------------------------
    # Public Execution
    # -----------------------------------------------------------------------

    async def plan(
        self,
        app_description: str,
        requirements: DesignRequirements | None = None,
        max_retries: int = 2,
        planning_context: str | None = None,
        project_id: uuid.UUID | None = None,
        catalog_context: list[dict[str, Any]] | None = None,
        functional_requirements: list[FunctionalRequirement] | None = None,
        platform_choices: dict[str, str] | None = None,
    ) -> PlannerState:
        """Run the full LangGraph planning pipeline."""
        reqs_dict = (
            requirements.model_dump()
            if requirements
            else DesignRequirements().model_dump()
        )

        initial_state: PlannerState = {
            "app_description": app_description,
            "planning_context": planning_context or "",
            "project_id": str(project_id or uuid.UUID(int=0)),
            "catalog_context": [
                json.dumps(item, sort_keys=True) for item in (catalog_context or [])
            ],
            "platform_choices": platform_choices or {},
            "catalog_slugs": [item["slug"] for item in (catalog_context or [])],
            "functional_requirements": [
                item.model_dump(mode="json") for item in (functional_requirements or [])
            ],
            "requirements": reqs_dict,
            "retrieved_evidence": [],
            "raw_llm_output": None,
            "proposal": None,
            "architecture_ir": None,
            "adrs": None,
            "validation_issues": [],
            "is_valid": False,
            "retry_count": 0,
            "max_retries": max_retries,
            "error_message": None,
        }

        final_state = await self.workflow.ainvoke(initial_state)
        return final_state
