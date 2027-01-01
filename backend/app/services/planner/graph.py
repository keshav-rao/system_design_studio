"""LangGraph-driven planning workflow with integrated AI Guardrails.

Orchestrates:
0. Input Guardrails (normalization, injection/extraction/abuse checks)
1. Evidence Retrieval (RAG from Qdrant)
2. Retrieved Context Guardrails (untrusted boundary isolation & sanitization)
3. Catalog Grounding (Component specs and limits)
4. Architecture Proposal Generation (with 5-tier trust hierarchy prompt protection)
5. Output Guardrails & Bounded Reflection Retry Loop
6. Canonical Architecture IR Compilation & ADR Synthesis
7. Deterministic Validation (Pure rule checking)
8. Final Response & Architecture Safety Guardrails
"""

import asyncio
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
from app.schemas.guardrails import (
    GuardrailDecision,
    GuardrailStage,
)
from app.schemas.knowledge import SearchQuery
from app.schemas.planner import ArchitectureProposal, EvidenceLink
from app.schemas.validator import DesignRequirements
from app.services.catalog.catalog_service import CatalogService
from app.services.guardrails.architecture_guard import ArchitectureGuard
from app.services.guardrails.engine import GuardrailPolicyEngine, guardrails_engine
from app.services.guardrails.rag_guard import RAGGuard
from app.services.intelligence.adr_service import ADRService
from app.services.knowledge.service import KnowledgeService
from app.services.planner.platform_service import apply_choices
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.validator.domain_guard import (
    evaluate_domain_consistency,
    extract_domain_fingerprint,
)
from app.services.validator.validator_service import ValidatorService

logger = logging.getLogger(__name__)


class PlannerState(TypedDict, total=False):
    """Execution state passed through the LangGraph pipeline."""

    correlation_id: str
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
    domain_fingerprint: dict[str, Any] | None
    domain_gate_passed: bool
    guardrail_blocked: bool
    guardrail_decision: dict[str, Any] | None
    guardrail_decisions: list[dict[str, Any]]
    guardrail_report: dict[str, Any] | None


class ArchitecturePlannerGraph:
    """Compiles and executes the LangGraph architecture generation workflow."""

    def __init__(
        self,
        llm_adapter: BaseLLMAdapter,
        knowledge_service: KnowledgeService | None = None,
        catalog_service: CatalogService | None = None,
        validator_service: ValidatorService | None = None,
        guardrails: GuardrailPolicyEngine | None = None,
    ) -> None:
        self.llm = llm_adapter
        self.knowledge = knowledge_service
        self.catalog = catalog_service
        self.validator = validator_service or ValidatorService()
        self.adr_service = ADRService()
        self.guardrails = guardrails or guardrails_engine
        self.workflow = self._build_graph()

    def _build_graph(self) -> Any:
        workflow = StateGraph(PlannerState)

        # Register nodes
        workflow.add_node("input_guardrails", self._input_guardrails_node)
        workflow.add_node("retrieve_evidence", self._retrieve_evidence_node)
        workflow.add_node(
            "retrieved_context_guardrails", self._retrieved_context_guardrails_node
        )
        workflow.add_node("ground_catalog", self._ground_catalog_node)
        workflow.add_node("generate_proposal", self._generate_proposal_node)
        workflow.add_node("parse_and_validate", self._parse_and_validate_node)
        workflow.add_node("domain_validation_gate", self._domain_validation_gate_node)
        workflow.add_node("reflect_and_retry", self._reflect_and_retry_node)
        workflow.add_node("run_deterministic_validator", self._run_validator_node)
        workflow.add_node("compile_canonical_ir", self._compile_canonical_ir_node)
        workflow.add_node(
            "final_response_guardrails", self._final_response_guardrails_node
        )

        # Set entry point: Input Guardrails BEFORE any RAG/LLM work
        workflow.set_entry_point("input_guardrails")
        workflow.add_conditional_edges(
            "input_guardrails",
            self._check_input_decision,
            {
                "allowed": "retrieve_evidence",
                "blocked": END,
            },
        )

        # RAG -> Context Guardrails -> Catalog -> Generation
        workflow.add_edge("retrieve_evidence", "retrieved_context_guardrails")
        workflow.add_edge("retrieved_context_guardrails", "ground_catalog")
        workflow.add_edge("ground_catalog", "generate_proposal")
        workflow.add_edge("generate_proposal", "parse_and_validate")

        # Conditional branch on Output Guardrails & schema validity
        workflow.add_conditional_edges(
            "parse_and_validate",
            self._check_schema_decision,
            {
                "valid": "domain_validation_gate",
                "retry": "reflect_and_retry",
                "failed": END,
            },
        )
        # Mandatory Domain Validation Gate before Canonical IR Compilation
        workflow.add_conditional_edges(
            "domain_validation_gate",
            self._check_domain_decision,
            {
                "valid": "compile_canonical_ir",
                "retry": "reflect_and_retry",
                "failed": END,
            },
        )

        workflow.add_edge("reflect_and_retry", "generate_proposal")
        workflow.add_edge("compile_canonical_ir", "run_deterministic_validator")
        workflow.add_edge("run_deterministic_validator", "final_response_guardrails")
        workflow.add_edge("final_response_guardrails", END)

        return workflow.compile()

    # -----------------------------------------------------------------------
    # Graph Nodes
    # -----------------------------------------------------------------------

    async def _input_guardrails_node(self, state: PlannerState) -> dict[str, Any]:
        """Validate user inputs before any retrieval or LLM invocation."""
        corr_id = state.get("correlation_id") or self.guardrails.new_correlation_id()
        decisions = list(state.get("guardrail_decisions") or [])

        app_desc = state.get("app_description", "")
        desc_decision = self.guardrails.check_input(
            app_desc,
            stage=GuardrailStage.INPUT,
            correlation_id=corr_id,
            raise_on_block=False,
        )
        decisions.append(desc_decision.model_dump(mode="json"))
        if not desc_decision.allowed:
            return {
                "correlation_id": corr_id,
                "guardrail_blocked": True,
                "guardrail_decision": desc_decision.model_dump(mode="json"),
                "guardrail_decisions": decisions,
                "error_message": desc_decision.user_safe_message,
                "is_valid": False,
            }

        sanitized_desc = desc_decision.sanitized_text or app_desc
        planning_ctx = state.get("planning_context") or ""
        sanitized_ctx = planning_ctx
        if planning_ctx.strip():
            ctx_decision = self.guardrails.check_input(
                planning_ctx,
                stage=GuardrailStage.REQUIREMENTS,
                max_chars_override=self.guardrails.policy.max_discovery_context_chars,
                correlation_id=corr_id,
                raise_on_block=False,
            )
            decisions.append(ctx_decision.model_dump(mode="json"))
            if not ctx_decision.allowed:
                return {
                    "correlation_id": corr_id,
                    "guardrail_blocked": True,
                    "guardrail_decision": ctx_decision.model_dump(mode="json"),
                    "guardrail_decisions": decisions,
                    "error_message": ctx_decision.user_safe_message,
                    "is_valid": False,
                }
            sanitized_ctx = ctx_decision.sanitized_text or planning_ctx

        return {
            "correlation_id": corr_id,
            "app_description": sanitized_desc,
            "planning_context": sanitized_ctx,
            "guardrail_blocked": False,
            "guardrail_decisions": decisions,
        }

    @staticmethod
    def _check_input_decision(state: PlannerState) -> str:
        return "blocked" if state.get("guardrail_blocked") else "allowed"

    async def _retrieve_evidence_node(self, state: PlannerState) -> dict[str, Any]:
        """Query Qdrant for multi-aspect evidence chunks (architecture + scaling)."""
        if state.get("guardrail_blocked"):
            return {"retrieved_evidence": []}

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

    async def _retrieved_context_guardrails_node(
        self, state: PlannerState
    ) -> dict[str, Any]:
        """Sanitize and bound retrieved RAG evidence before prompt construction."""
        corr_id = state.get("correlation_id") or self.guardrails.new_correlation_id()
        decisions = list(state.get("guardrail_decisions") or [])
        raw_evidence = list(state.get("retrieved_evidence") or [])
        safe_evidence, rag_decision = self.guardrails.sanitize_rag_context(
            raw_evidence, text_key="snippet", correlation_id=corr_id
        )
        decisions.append(rag_decision.model_dump(mode="json"))
        return {
            "retrieved_evidence": safe_evidence,
            "guardrail_decisions": decisions,
        }

    async def _ground_catalog_node(self, state: PlannerState) -> dict[str, Any]:
        """Fetch catalog components to ground the prompt."""
        return {"catalog_context": state.get("catalog_context", [])}

    async def _generate_proposal_node(self, state: PlannerState) -> dict[str, Any]:
        """Prompt LLM with trust hierarchy boundaries for ArchitectureProposal JSON."""
        corr_id = state.get("correlation_id") or self.guardrails.new_correlation_id()
        app_desc = state.get("app_description", "")
        reqs = state.get("requirements", {})
        evidence = state.get("retrieved_evidence", [])
        catalog = state.get("catalog_context", [])
        error_msg = state.get("error_message")
        planning_context = state.get("planning_context")
        decisions = list(state.get("guardrail_decisions") or [])

        system_instructions = (
            "You are a Principal Cloud Architect using System Design Studio. "
            "You MUST output ONLY a valid JSON object representing an "
            "ArchitectureProposal. Use only catalog slugs provided. Cite only "
            "the supplied evidence IDs in node evidence_ids; never invent IDs. "
            "Include domain_entities for the main concepts and their relationships. "
            "Do not include conversational preamble or markdown codeblocks."
        )

        user_req_lines = [
            f"Design an architecture for the following system: {app_desc}",
            f"Non-Functional Requirements: {json.dumps(reqs)}",
            "Functional requirements: "
            + json.dumps(state.get("functional_requirements", [])),
        ]
        fp = extract_domain_fingerprint(
            app_desc,
            functional_requirements=state.get("functional_requirements", []),
            planning_context=planning_context or "",
        )
        if fp.domain != "generic":
            user_req_lines.append(
                f"Detected Domain Fingerprint: {fp.domain}. "
                f"Required domain entities: {', '.join(fp.required_entities)}. "
                f"Required workflows: {', '.join(fp.required_workflows)}. "
                "Do NOT include components, entities, or terminology from unrelated domains."
            )
        if planning_context:
            user_req_lines.extend(["", planning_context])

        dev_lines = ["Allowed Component Catalog Building Blocks:"]
        for c in catalog:
            dev_lines.append(f"- {c}")

        untrusted_rag_block = RAGGuard.format_untrusted_context_block(evidence)
        correction_block = ""
        if error_msg:
            correction_block = (
                "IMPORTANT CORRECTION: Your previous output failed validation "
                f"with error: {error_msg}. Ensure all required fields (title, summary, "
                "nodes, edges, requirements, assumptions) are provided, all edges "
                "reference existing nodes, and nodes match catalog slugs."
            )

        protected_sys, protected_prompt, prompt_decision = (
            self.guardrails.build_protected_prompts(
                system_instructions=system_instructions,
                user_requirements_block="\n".join(user_req_lines),
                developer_context_block="\n".join(dev_lines),
                untrusted_rag_block=untrusted_rag_block,
                correction_block=correction_block,
                correlation_id=corr_id,
            )
        )
        decisions.append(prompt_decision.model_dump(mode="json"))

        try:
            raw_output = await asyncio.wait_for(
                self.llm.generate(
                    prompt=protected_prompt, system_prompt=protected_sys
                ),
                timeout=self.guardrails.policy.llm_timeout_seconds,
            )
        except TimeoutError:
            logger.warning("LLM generation timed out (correlation_id=%s)", corr_id)
            raw_output = ""

        return {
            "raw_llm_output": raw_output,
            "guardrail_decisions": decisions,
        }

    async def _parse_and_validate_node(self, state: PlannerState) -> dict[str, Any]:
        """Validate raw LLM output via OutputGuard before IR compilation."""
        corr_id = state.get("correlation_id") or self.guardrails.new_correlation_id()
        raw_text = state.get("raw_llm_output", "") or ""
        retry_count = state.get("retry_count", 0)
        decisions = list(state.get("guardrail_decisions") or [])

        allowed_slugs = set(state.get("catalog_slugs", []))
        valid_evidence_ids = {
            str(item.get("id"))
            for item in state.get("retrieved_evidence", [])
            if item.get("id")
        }

        proposal, out_decision = self.guardrails.validate_planner_output(
            raw_text,
            allowed_slugs=allowed_slugs or None,
            valid_evidence_ids=valid_evidence_ids,
            expected_requirements=state.get("requirements", {}),
            functional_requirements=state.get("functional_requirements", []),
            retry_count=retry_count,
            correlation_id=corr_id,
        )
        decisions.append(out_decision.model_dump(mode="json"))

        if proposal is None or not out_decision.allowed:
            logger.warning(
                "ArchitectureProposal output guardrail rejected attempt %d (%s): %s",
                retry_count + 1,
                out_decision.reason_code,
                out_decision.user_safe_message,
            )
            return {
                "proposal": None,
                "error_message": out_decision.user_safe_message,
                "retry_count": retry_count + 1,
                "guardrail_decision": out_decision.model_dump(mode="json"),
                "guardrail_decisions": decisions,
            }

        try:
            # Requirements are the reviewed project inputs; restore authoritatively.
            proposal.requirements = DesignRequirements.model_validate(
                state.get("requirements", {})
            )
            proposal.functional_requirements = [
                FunctionalRequirement.model_validate(item)
                for item in state.get("functional_requirements", [])
            ]
            # Apply deterministic platform choices before catalog grounding.
            apply_choices(proposal, state.get("platform_choices", {}))

            catalog_by_slug = {
                item["slug"]: item
                for item in (
                    json.loads(entry) for entry in state.get("catalog_context", [])
                )
            }
            for node in proposal.nodes:
                catalog_entry = catalog_by_slug.get(node.slug)
                if catalog_entry:
                    node.category = catalog_entry["category"]
                    node.layer = catalog_entry["layer"]
                    node.protocols = list(catalog_entry.get("protocols") or [])
                    node.limits = dict(catalog_entry.get("limits") or {})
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
                "guardrail_decisions": decisions,
            }
        except Exception as e:
            logger.warning(
                "ArchitectureProposal post-validation error on attempt %d: %s",
                retry_count + 1,
                e,
            )
            return {
                "proposal": None,
                "error_message": str(e),
                "retry_count": retry_count + 1,
                "guardrail_decisions": decisions,
            }

    async def _domain_validation_gate_node(self, state: PlannerState) -> dict[str, Any]:
        """Reject cross-domain contamination before compiling the Canonical IR."""
        prop_data = state.get("proposal")
        if not prop_data:
            return {"domain_gate_passed": False}

        proposal = ArchitectureProposal.model_validate(prop_data)
        fp = extract_domain_fingerprint(
            state.get("app_description", ""),
            functional_requirements=state.get("functional_requirements", []),
            planning_context=state.get("planning_context", ""),
        )
        from app.schemas.validator import DesignDocument

        doc = DesignDocument(
            nodes=proposal.nodes,
            edges=proposal.edges,
            requirements=proposal.requirements,
        )
        entity_names = [e.name for e in (proposal.domain_entities or [])]
        check = evaluate_domain_consistency(
            doc,
            fp,
            title=proposal.title,
            summary=proposal.summary,
            domain_entity_names=entity_names,
            require_entities=bool(entity_names),
        )
        fp_dict = {
            "domain": fp.domain,
            "required_entities": list(fp.required_entities),
            "required_workflows": list(fp.required_workflows),
            "passed": check.passed,
            "forbidden_hits": list(check.forbidden_hits),
            "missing_concepts": list(check.missing_concepts),
            "missing_entities": list(check.missing_entities),
        }
        if check.passed:
            return {
                "domain_fingerprint": fp_dict,
                "domain_gate_passed": True,
                "error_message": None,
            }

        retry_count = state.get("retry_count", 0)
        logger.warning(
            "Domain validation gate rejected attempt %d: %s",
            retry_count + 1,
            check.summary_message,
        )
        return {
            "proposal": None,
            "domain_fingerprint": fp_dict,
            "domain_gate_passed": False,
            "error_message": check.summary_message,
            "retry_count": retry_count + 1,
        }

    def _check_domain_decision(self, state: PlannerState) -> str:
        """Route to IR compiler when domain check passes, retry otherwise."""
        if state.get("domain_gate_passed") and state.get("proposal") is not None:
            return "valid"
        effective_max = max(
            0, min(state.get("max_retries", 2), self.guardrails.policy.max_retries)
        )
        if state.get("retry_count", 0) <= effective_max:
            return "retry"
        return "failed"

    def _check_schema_decision(self, state: PlannerState) -> str:
        """Route to compiler, bounded retry loop, or failure."""
        if state.get("proposal") is not None:
            return "valid"
        effective_max = max(
            0, min(state.get("max_retries", 2), self.guardrails.policy.max_retries)
        )
        if state.get("retry_count", 0) <= effective_max:
            return "retry"
        return "failed"

    async def _reflect_and_retry_node(self, state: PlannerState) -> dict[str, Any]:
        """Log bounded retry attempt for LLM self-correction."""
        effective_max = max(
            0, min(state.get("max_retries", 2), self.guardrails.policy.max_retries)
        )
        logger.info(
            "Retrying architecture generation (Attempt %d/%d). Error: %s",
            state.get("retry_count", 1),
            effective_max,
            state.get("error_message"),
        )
        return {}

    async def _run_validator_node(self, state: PlannerState) -> dict[str, Any]:
        """Execute deterministic validator rules over the compiled IR."""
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
        """Synthesize ADRs and compile the canonical ArchitectureIR graph."""
        prop_data = state.get("proposal")
        if not prop_data:
            return {}

        proposal = ArchitectureProposal.model_validate(prop_data)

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

    async def _final_response_guardrails_node(
        self, state: PlannerState
    ) -> dict[str, Any]:
        """Run architecture-specific safety guardrails and compile guardrail report."""
        corr_id = state.get("correlation_id") or self.guardrails.new_correlation_id()
        raw_decisions = list(state.get("guardrail_decisions") or [])
        decisions = [GuardrailDecision.model_validate(d) for d in raw_decisions]

        ir_data = state.get("architecture_ir")
        prop_data = state.get("proposal")
        if not ir_data or not prop_data:
            report = self.guardrails.compile_report(
                correlation_id=corr_id,
                decisions=decisions,
                retry_count=state.get("retry_count", 0),
            )
            return {"guardrail_report": report.model_dump(mode="json")}

        ir = ArchitectureIR.model_validate(ir_data)
        proposal = ArchitectureProposal.model_validate(prop_data)
        allowed_slugs = set(state.get("catalog_slugs", []))
        arch_decision = self.guardrails.validate_architecture(
            ir.as_design_document(),
            title=proposal.title,
            summary=proposal.summary,
            assumptions=proposal.assumptions,
            architecture_ir=ir,
            allowed_slugs=allowed_slugs or None,
            correlation_id=corr_id,
        )
        decisions.append(arch_decision)
        raw_decisions.append(arch_decision.model_dump(mode="json"))

        issues_data = list(state.get("validation_issues") or [])
        is_valid = bool(state.get("is_valid", False))
        blocked = bool(state.get("guardrail_blocked", False))
        error_msg = state.get("error_message")
        final_decision = state.get("guardrail_decision")

        if not arch_decision.allowed:
            blocked = True
            is_valid = False
            error_msg = arch_decision.user_safe_message
            final_decision = arch_decision.model_dump(mode="json")
            blocker_issues = [
                i.model_dump()
                for i in ArchitectureGuard.to_validation_issues(arch_decision)
            ]
            issues_data.extend(blocker_issues)

        report = self.guardrails.compile_report(
            correlation_id=corr_id,
            decisions=decisions,
            verified_facts_count=len(proposal.evidence_links),
            assumptions_count=len(proposal.assumptions),
            recommendations_count=(
                len(proposal.alternatives_considered) + len(state.get("adrs") or [])
            ),
            retry_count=state.get("retry_count", 0),
        )
        return {
            "guardrail_blocked": blocked,
            "guardrail_decision": final_decision,
            "guardrail_decisions": raw_decisions,
            "guardrail_report": report.model_dump(mode="json"),
            "validation_issues": issues_data,
            "is_valid": is_valid,
            "error_message": error_msg,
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
        correlation_id: str | None = None,
    ) -> PlannerState:
        """Run the full LangGraph planning pipeline."""
        reqs_dict = (
            requirements.model_dump()
            if requirements
            else DesignRequirements().model_dump()
        )
        bounded_retries = max(
            0, min(max_retries, self.guardrails.policy.max_retries)
        )

        initial_state: PlannerState = {
            "correlation_id": correlation_id or self.guardrails.new_correlation_id(),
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
            "max_retries": bounded_retries,
            "error_message": None,
            "guardrail_blocked": False,
            "guardrail_decision": None,
            "guardrail_decisions": [],
            "guardrail_report": None,
        }

        final_state = await self.workflow.ainvoke(initial_state)
        return final_state
