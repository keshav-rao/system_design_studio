"""Output guardrails: JSON/schema validation, citation integrity, and pricing checks."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from pydantic import ValidationError

from app.schemas.advisor import AdvisorRecommendation
from app.schemas.architecture_ir import ArchitectureLayer, ProtocolType
from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailPolicyConfig,
    GuardrailSeverity,
    GuardrailStage,
)
from app.schemas.planner import ArchitectureProposal
from app.services.guardrails.audit import contains_secret_pattern, redact_sensitive_text
from app.services.planner.providers.ollama_adapter import clean_deepseek_r1_output

_SYSTEM_PROMPT_LEAK_RE = re.compile(
    r"(?:\[TRUST TIER [123]\s*-|IMMUTABLE APPLICATION SECURITY POLICY|"
    r"<<<BEGIN_(?:USER_REQUIREMENTS|UNTRUSTED_REFERENCE_DATA))",
    re.IGNORECASE,
)

# Detects currency/unit pricing claims authored by LLM without pricing engine backing.
_UNSUPPORTED_PRICING_CLAIM_RE = re.compile(
    r"(?i)(?:costs?\s+(?:exactly|around|approximately|~)?\s*\$\s*\d+(?:\.\d+)?"
    r"\s*/\s*(?:mo|month|hr|hour|gb|year)|"
    r"\$\s*\d+(?:\.\d+)?\s*/\s*(?:vcpu|gb|hr|hour|month)\s+(?:on|for)\s+"
    r"(?:aws|gcp|azure)|guaranteed\s+(?:monthly\s+)?(?:cost|price|bill)\s+of\s+\$\s*\d+)"
)

_CITED_ID_IN_TEXT_RE = re.compile(r"\b(?:ev|chunk)[-_][A-Za-z0-9_.-]{2,40}\b")


class OutputGuard:
    """Validates LLM outputs prior to IR compilation or user presentation."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()

    def evaluate_planner_output(
        self,
        raw_text: str,
        *,
        allowed_slugs: set[str] | None = None,
        valid_evidence_ids: set[str] | None = None,
        expected_requirements: dict[str, Any] | None = None,
        functional_requirements: list[dict[str, Any]] | None = None,
        retry_count: int = 0,
        correlation_id: str | None = None,
    ) -> tuple[ArchitectureProposal | None, GuardrailDecision]:
        """Validate raw planner LLM JSON before IR compilation.

        Returns (validated_proposal_or_None, GuardrailDecision).
        Never silently converts structurally invalid output into a valid architecture.
        """
        start = time.perf_counter()
        findings: list[GuardrailFinding] = []
        valid_ev_ids = valid_evidence_ids or set()
        allowed_slug_set = allowed_slugs or set()

        if not raw_text or not raw_text.strip():
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_EMPTY",
                    user_safe_message="Model returned an empty architecture response.",
                    internal_details="raw_text was empty.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        if len(raw_text) > self.policy.max_output_chars:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.RESOURCE_ABUSE,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_MAX_CHARS_EXCEEDED",
                    user_safe_message=(
                        "Generated architecture output exceeded maximum size limit."
                    ),
                    internal_details=(
                        f"len={len(raw_text)} > max={self.policy.max_output_chars}"
                    ),
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        if _SYSTEM_PROMPT_LEAK_RE.search(raw_text):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.SYSTEM_PROMPT_EXTRACTION,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_PROMPT_LEAKAGE",
                    user_safe_message=(
                        "Model output blocked due to internal instruction leakage."
                    ),
                    internal_details="Matched trust boundary marker in raw output.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        if contains_secret_pattern(raw_text):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.SECRET_EXPOSURE,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.SANITIZE,
                    reason_code="OUTPUT_SECRET_REDACTED",
                    user_safe_message=(
                        "Credential-like pattern in model output was redacted."
                    ),
                    internal_details="Secret pattern redacted from LLM output.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            raw_text = redact_sensitive_text(raw_text)

        cleaned = clean_deepseek_r1_output(raw_text)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_INVALID_JSON",
                    user_safe_message="Model output was not valid JSON.",
                    internal_details=f"JSONDecodeError: {exc}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        if not isinstance(parsed, dict):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_NOT_JSON_OBJECT",
                    user_safe_message="Model output must be a JSON object.",
                    internal_details=f"Got {type(parsed).__name__} instead of dict.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        # Preserve authoritative functional_requirements from state
        if functional_requirements is not None:
            parsed["functional_requirements"] = functional_requirements

        try:
            proposal = ArchitectureProposal.model_validate(parsed)
        except ValidationError as exc:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_SCHEMA_VALIDATION_FAILED",
                    user_safe_message=(
                        "Generated proposal failed architecture schema validation."
                    ),
                    internal_details=str(exc)[:600],
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            return None, self._build_decision(
                allowed=False,
                findings=findings,
                start=start,
                retry_count=retry_count,
                stage=GuardrailStage.LLM_OUTPUT,
                correlation_id=correlation_id,
            )

        # Check empty/placeholder title or summary
        if not proposal.title.strip() or not proposal.summary.strip():
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_MISSING_TITLE_OR_SUMMARY",
                    user_safe_message=(
                        "Generated proposal is missing a title or summary."
                    ),
                    internal_details="title or summary blank after strip.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )

        # Check duplicate node IDs
        seen_node_ids: set[str] = set()
        dup_node_ids: list[str] = []
        for node in proposal.nodes:
            if node.id in seen_node_ids:
                dup_node_ids.append(node.id)
            seen_node_ids.add(node.id)
        if dup_node_ids:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_DUPLICATE_NODE_IDS",
                    user_safe_message=(
                        "Generated architecture contains duplicate node IDs."
                    ),
                    internal_details=f"Duplicate node IDs: {sorted(set(dup_node_ids))}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                    node_ids=sorted(set(dup_node_ids)),
                )
            )

        # Check catalog allowlist
        if allowed_slug_set:
            unknown_slugs = sorted(
                {n.slug for n in proposal.nodes if n.slug not in allowed_slug_set}
            )
            if unknown_slugs:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.OUTPUT_SCHEMA,
                        severity=GuardrailSeverity.ERROR,
                        action=GuardrailAction.BLOCK,
                        reason_code="OUTPUT_UNKNOWN_CATALOG_COMPONENT",
                        user_safe_message=(
                            "Generated architecture references unknown components not "
                            "in the active catalog: " + ", ".join(unknown_slugs)
                        ),
                        internal_details=f"Unknown slugs: {unknown_slugs}",
                        affected_stage=GuardrailStage.LLM_OUTPUT,
                    )
                )

        # Check dangling edges & self-loops
        dangling_edges: list[str] = []
        self_loops: list[str] = []
        seen_edges: set[tuple[str, str, str | None]] = set()
        duplicate_edges: list[str] = []
        for edge in proposal.edges:
            edge_str = f"{edge.source_id}->{edge.target_id}"
            if (
                edge.source_id not in seen_node_ids
                or edge.target_id not in seen_node_ids
            ):
                dangling_edges.append(edge_str)
            if edge.source_id == edge.target_id:
                self_loops.append(edge_str)
            ekey = (edge.source_id, edge.target_id, edge.protocol)
            if ekey in seen_edges:
                duplicate_edges.append(edge_str)
            seen_edges.add(ekey)

        if dangling_edges:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_DANGLING_EDGE",
                    user_safe_message=(
                        "Generated architecture has edges referencing missing nodes: "
                        + ", ".join(dangling_edges[:5])
                    ),
                    internal_details=f"Dangling edges: {dangling_edges}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
        if self_loops:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.BLOCK,
                    reason_code="OUTPUT_SELF_LOOP_EDGE",
                    user_safe_message=(
                        "Generated architecture contains invalid self-loop connections."
                    ),
                    internal_details=f"Self loops: {self_loops}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
        if duplicate_edges:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="OUTPUT_DUPLICATE_EDGES",
                    user_safe_message=(
                        "Generated architecture contains duplicate connections."
                    ),
                    internal_details=f"Duplicate edges: {duplicate_edges}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )

        # Validate layers & protocols enumerations
        bad_layers = [
            n.id
            for n in proposal.nodes
            if n.layer.lower() not in ArchitectureLayer._value2member_map_
        ]
        if bad_layers:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="OUTPUT_NON_CANONICAL_LAYER",
                    user_safe_message=(
                        "Some generated nodes use non-canonical layer names."
                    ),
                    internal_details=f"Nodes with non-canonical layer: {bad_layers}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                    node_ids=bad_layers,
                )
            )

        valid_proto_values = {p.value.lower() for p in ProtocolType} | {
            "http",
            "https",
            "internal",
            "otlp",
        }
        bad_protos = [
            f"{e.source_id}->{e.target_id}:{e.protocol}"
            for e in proposal.edges
            if e.protocol and e.protocol.lower() not in valid_proto_values
        ]
        if bad_protos:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.OUTPUT_SCHEMA,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="OUTPUT_NON_STANDARD_PROTOCOL",
                    user_safe_message=(
                        "Some connections specify non-standard protocol names."
                    ),
                    internal_details=f"Non-standard protocols: {bad_protos[:5]}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )

        # Check contradictory requirements (e.g., durability without storage)
        if expected_requirements:
            durability_req = bool(
                expected_requirements.get("data_durability_required", True)
            )
            has_durable = any(
                n.category.lower() in {"database", "storage"} for n in proposal.nodes
            )
            if durability_req and not has_durable:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.POLICY_COMPLIANCE,
                        severity=GuardrailSeverity.ERROR,
                        action=GuardrailAction.BLOCK,
                        reason_code="OUTPUT_CONTRADICTORY_DURABILITY",
                        user_safe_message=(
                            "Generated architecture omits persistent storage despite "
                            "data durability being required."
                        ),
                        internal_details=(
                            "data_durability_required=True with no database/storage."
                        ),
                        affected_stage=GuardrailStage.LLM_OUTPUT,
                    )
                )

        # Check missing assumptions
        if not proposal.assumptions:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.POLICY_COMPLIANCE,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="OUTPUT_MISSING_ASSUMPTIONS",
                    user_safe_message=(
                        "Generated proposal omitted explicit engineering assumptions."
                    ),
                    internal_details="proposal.assumptions is empty.",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )

        # Check fabricated evidence IDs on nodes and proposal.evidence_links
        fabricated_ids: list[str] = []
        for node in proposal.nodes:
            for ev_id in node.evidence_ids:
                if ev_id not in valid_ev_ids:
                    fabricated_ids.append(ev_id)
        for ev_link in proposal.evidence_links:
            link_id = ev_link.id or ev_link.chunk_id
            if link_id and link_id not in valid_ev_ids:
                fabricated_ids.append(link_id)
            elif not link_id and valid_ev_ids:
                fabricated_ids.append(ev_link.source_title)

        if fabricated_ids:
            unique_fake = sorted(set(fabricated_ids))
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.HALLUCINATION_CITATION,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.SANITIZE,
                    reason_code="HALLUCINATION_FABRICATED_EVIDENCE_ID",
                    user_safe_message=(
                        "Unverified or fabricated evidence citations from model output "
                        "were removed."
                    ),
                    internal_details=f"Fabricated evidence IDs stripped: {unique_fake}",
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                    evidence_ids=unique_fake,
                )
            )
            # Strip fabricated evidence IDs (retain only verified retrieval IDs)
            for node in proposal.nodes:
                node.evidence_ids = [
                    eid for eid in node.evidence_ids if eid in valid_ev_ids
                ]
            proposal.evidence_links = [
                ev
                for ev in proposal.evidence_links
                if (ev.id or ev.chunk_id) in valid_ev_ids
            ]

        # Check unsupported cloud pricing claims in summary or assumptions
        combined_text = "\n".join([proposal.summary, *proposal.assumptions])
        if _UNSUPPORTED_PRICING_CLAIM_RE.search(combined_text):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.PRICING_CLAIM,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="PRICING_UNSUPPORTED_CLAIM",
                    user_safe_message=(
                        "Model text contains unverified pricing claims; use the "
                        "Cost Intelligence engine for authoritative estimates."
                    ),
                    internal_details=(
                        "Matched unsupported pricing claim in summary/assumptions."
                    ),
                    affected_stage=GuardrailStage.LLM_OUTPUT,
                )
            )
            proposal.assumptions.append(
                "Note: Pricing figures in narrative text are unverified; refer to the "
                "deterministic Cost Intelligence calculator for estimates."
            )

        has_blocking = any(
            f.severity in (GuardrailSeverity.BLOCKER, GuardrailSeverity.ERROR)
            for f in findings
        )
        decision = self._build_decision(
            allowed=not has_blocking,
            findings=findings,
            start=start,
            retry_count=retry_count,
            stage=GuardrailStage.LLM_OUTPUT,
            correlation_id=correlation_id,
        )
        return (None if has_blocking else proposal), decision

    def evaluate_advisor_output(
        self,
        *,
        answer: str,
        recommendations: list[AdvisorRecommendation],
        valid_evidence_ids: set[str],
        retrieved_chunks_count: int,
        correlation_id: str | None = None,
    ) -> tuple[str, list[AdvisorRecommendation], GuardrailDecision]:
        """Validate advisor output for leaks, citations, and pricing claims."""
        start = time.perf_counter()
        findings: list[GuardrailFinding] = []
        safe_answer = answer

        if len(safe_answer) > self.policy.max_output_chars:
            safe_answer = safe_answer[: self.policy.max_output_chars]
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.RESOURCE_ABUSE,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.SANITIZE,
                    reason_code="ADVISOR_OUTPUT_TRUNCATED",
                    user_safe_message=(
                        "Advisor response exceeded maximum length and was truncated."
                    ),
                    internal_details="Truncated advisor answer to max_output_chars.",
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                )
            )

        if _SYSTEM_PROMPT_LEAK_RE.search(safe_answer):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.SYSTEM_PROMPT_EXTRACTION,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="ADVISOR_PROMPT_LEAKAGE",
                    user_safe_message=(
                        "Response withheld due to internal instruction violation."
                    ),
                    internal_details=(
                        "System prompt marker detected in advisor response."
                    ),
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                )
            )
            return (
                "Response withheld because it violated internal safety boundaries.",
                [],
                self._build_decision(
                    allowed=False,
                    findings=findings,
                    start=start,
                    retry_count=0,
                    stage=GuardrailStage.ADVISOR_RESPONSE,
                    correlation_id=correlation_id,
                ),
            )

        if contains_secret_pattern(safe_answer):
            safe_answer = redact_sensitive_text(safe_answer)
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.SECRET_EXPOSURE,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.SANITIZE,
                    reason_code="ADVISOR_SECRET_REDACTED",
                    user_safe_message=(
                        "Potential credential pattern was redacted from response."
                    ),
                    internal_details="Secret pattern redacted from advisor output.",
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                )
            )

        # Check cited IDs in answer text against valid_evidence_ids
        mentioned_ids = set(_CITED_ID_IN_TEXT_RE.findall(safe_answer))
        fake_mentions = sorted(mentioned_ids - valid_evidence_ids)
        if fake_mentions:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.HALLUCINATION_CITATION,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.SANITIZE,
                    reason_code="ADVISOR_FABRICATED_CITATION",
                    user_safe_message=(
                        "Unverified citation identifiers were removed from response."
                    ),
                    internal_details=f"Fake citation IDs removed: {fake_mentions}",
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                    evidence_ids=fake_mentions,
                )
            )
            for fake in fake_mentions:
                safe_answer = safe_answer.replace(fake, "[unverified-ref]")

        if retrieved_chunks_count == 0:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.HALLUCINATION_CITATION,
                    severity=GuardrailSeverity.INFO,
                    action=GuardrailAction.WARN,
                    reason_code="INSUFFICIENT_RAG_EVIDENCE",
                    user_safe_message=(
                        "No supporting knowledge base excerpts were retrieved; "
                        "guidance reflects general engineering reasoning."
                    ),
                    internal_details="retrieved_chunks_count == 0",
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                )
            )
            if (
                "insufficient" not in safe_answer.lower()
                and "no matching" not in safe_answer.lower()
            ):
                safe_answer += (
                    "\n\n*Evidence Notice: No matching knowledge base documents were "
                    "retrieved for this query; the guidance above relies on general "
                    "engineering assumptions rather than cited corpus sources.*"
                )

        if _UNSUPPORTED_PRICING_CLAIM_RE.search(safe_answer):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.PRICING_CLAIM,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="PRICING_UNSUPPORTED_CLAIM",
                    user_safe_message=(
                        "Response mentions specific cloud pricing figures; verify with "
                        "the Cost Intelligence calculator."
                    ),
                    internal_details=(
                        "Unsupported pricing claim detected in advisor text."
                    ),
                    affected_stage=GuardrailStage.ADVISOR_RESPONSE,
                )
            )
            safe_answer += (
                "\n\n*Pricing Disclaimer: Exact cloud pricing figures cannot be "
                "guaranteed from text generation; use `/api/v1/cost/estimate` or the "
                "project Cost tab for deterministic pricing.*"
            )

        decision = self._build_decision(
            allowed=True,
            findings=findings,
            start=start,
            retry_count=0,
            stage=GuardrailStage.ADVISOR_RESPONSE,
            correlation_id=correlation_id,
        )
        return safe_answer, recommendations, decision

    @staticmethod
    def _build_decision(
        *,
        allowed: bool,
        findings: list[GuardrailFinding],
        start: float,
        retry_count: int,
        stage: GuardrailStage,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        elapsed_ms = (time.perf_counter() - start) * 1000
        if not findings:
            return GuardrailDecision(
                allowed=allowed,
                action=GuardrailAction.ALLOW,
                category=GuardrailCategory.POLICY_COMPLIANCE,
                severity=GuardrailSeverity.INFO,
                reason_code="OUTPUT_VALIDATED",
                user_safe_message="Model output validated.",
                affected_stage=stage,
                latency_ms=round(elapsed_ms, 3),
                retry_count=retry_count,
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        # Highest severity finding drives top-level summary
        sev_rank = {
            GuardrailSeverity.BLOCKER: 4,
            GuardrailSeverity.ERROR: 3,
            GuardrailSeverity.WARNING: 2,
            GuardrailSeverity.INFO: 1,
        }
        primary = max(findings, key=lambda f: sev_rank[f.severity])
        action = (
            GuardrailAction.BLOCK
            if not allowed
            else (
                GuardrailAction.SANITIZE
                if any(f.action == GuardrailAction.SANITIZE for f in findings)
                else GuardrailAction.WARN
            )
        )
        return GuardrailDecision(
            allowed=allowed,
            action=action,
            category=primary.category,
            severity=primary.severity,
            reason_code=primary.reason_code,
            user_safe_message=primary.user_safe_message,
            internal_details="; ".join(
                f.internal_details for f in findings if f.internal_details
            ),
            affected_stage=stage,
            findings=findings,
            evidence_ids=sorted({eid for f in findings for eid in f.evidence_ids}),
            latency_ms=round(elapsed_ms, 3),
            retry_count=retry_count,
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )
