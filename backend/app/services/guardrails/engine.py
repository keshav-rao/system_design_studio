"""Centralized AI Guardrails Policy & Decision Engine."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from pydantic import BaseModel

from app.schemas.advisor import AdvisorRecommendation
from app.schemas.architecture_ir import ArchitectureIR
from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailDecision,
    GuardrailPolicyConfig,
    GuardrailReport,
    GuardrailSafeFinding,
    GuardrailSeverity,
    GuardrailStage,
)
from app.schemas.planner import ArchitectureProposal
from app.schemas.validator import DesignDocument, ValidationResult
from app.services.guardrails.architecture_guard import ArchitectureGuard
from app.services.guardrails.audit import GuardrailAuditRecorder
from app.services.guardrails.exceptions import (
    GuardrailApprovalRequiredError,
    GuardrailBlockedError,
    GuardrailRateLimitError,
)
from app.services.guardrails.input_guard import InputGuard
from app.services.guardrails.output_guard import OutputGuard
from app.services.guardrails.prompt_guard import PromptGuard
from app.services.guardrails.rag_guard import RAGGuard
from app.services.guardrails.resource_guard import ResourceGuard
from app.services.guardrails.tool_guard import ToolGuard

T = TypeVar("T")


class GuardrailPolicyEngine:
    """Orchestrates all guardrail stages, policy configuration, and audit logging."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()
        self.audit = GuardrailAuditRecorder(enabled=self.policy.audit_log_enabled)
        self.input_guard = InputGuard(self.policy)
        self.rag_guard = RAGGuard(self.policy)
        self.prompt_guard = PromptGuard(self.policy)
        self.output_guard = OutputGuard(self.policy)
        self.architecture_guard = ArchitectureGuard(self.policy)
        self.tool_guard = ToolGuard(self.policy)
        self.resource_guard = ResourceGuard(self.policy)

    @staticmethod
    def new_correlation_id() -> str:
        return uuid.uuid4().hex[:16]

    def check_input(
        self,
        text: str,
        *,
        stage: GuardrailStage = GuardrailStage.INPUT,
        max_chars_override: int | None = None,
        correlation_id: str | None = None,
        raise_on_block: bool = True,
    ) -> GuardrailDecision:
        """Evaluate user input and optionally raise GuardrailBlockedError."""
        decision = self.input_guard.evaluate(
            text,
            stage=stage,
            max_chars_override=max_chars_override,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        if raise_on_block and not decision.allowed:
            raise GuardrailBlockedError(decision)
        return decision

    def check_rate_limit(
        self,
        subject_key: str,
        *,
        fingerprint_text: str | None = None,
        correlation_id: str | None = None,
        raise_on_block: bool = True,
    ) -> GuardrailDecision:
        """Evaluate request rate and duplicate-burst limits."""
        decision = self.resource_guard.check_rate_limit(
            subject_key,
            fingerprint_text=fingerprint_text,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        if raise_on_block and not decision.allowed:
            raise GuardrailRateLimitError(decision)
        return decision

    def check_upload(
        self,
        size_bytes: int,
        *,
        filename: str = "",
        correlation_id: str | None = None,
        raise_on_block: bool = True,
    ) -> GuardrailDecision:
        """Validate uploaded document size and extension."""
        decision = self.resource_guard.validate_upload_size(
            size_bytes, filename=filename, correlation_id=correlation_id
        )
        self.audit.record(decision)
        if raise_on_block and not decision.allowed:
            raise GuardrailBlockedError(decision)
        return decision

    def check_rag_ingestion(
        self,
        content: str,
        *,
        title: str = "",
        correlation_id: str | None = None,
        raise_on_block: bool = True,
    ) -> GuardrailDecision:
        """Validate and sanitize ingested RAG document content."""
        decision = self.rag_guard.evaluate_ingestion_content(
            content, title=title, correlation_id=correlation_id
        )
        self.audit.record(decision)
        if raise_on_block and not decision.allowed:
            raise GuardrailBlockedError(decision)
        return decision

    def sanitize_rag_context(
        self,
        evidence_items: list[dict[str, Any]],
        *,
        text_key: str = "snippet",
        correlation_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], GuardrailDecision]:
        """Sanitize and bound retrieved RAG evidence items."""
        safe_items, decision = self.rag_guard.sanitize_evidence_items(
            evidence_items, text_key=text_key, correlation_id=correlation_id
        )
        self.audit.record(decision)
        return safe_items, decision

    def build_protected_prompts(
        self,
        *,
        system_instructions: str,
        user_requirements_block: str,
        developer_context_block: str = "",
        untrusted_rag_block: str = "",
        correction_block: str = "",
        correlation_id: str | None = None,
    ) -> tuple[str, str, GuardrailDecision]:
        """Build prompts enforcing the 5-tier instruction trust hierarchy."""
        sys_p, user_p, decision = self.prompt_guard.build_protected_prompts(
            system_instructions=system_instructions,
            user_requirements_block=user_requirements_block,
            developer_context_block=developer_context_block,
            untrusted_rag_block=untrusted_rag_block,
            correction_block=correction_block,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        return sys_p, user_p, decision

    def validate_planner_output(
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
        """Validate raw LLM output before ArchitectureIR compilation."""
        proposal, decision = self.output_guard.evaluate_planner_output(
            raw_text,
            allowed_slugs=allowed_slugs,
            valid_evidence_ids=valid_evidence_ids,
            expected_requirements=expected_requirements,
            functional_requirements=functional_requirements,
            retry_count=retry_count,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        return proposal, decision

    def validate_advisor_output(
        self,
        *,
        answer: str,
        recommendations: list[AdvisorRecommendation],
        valid_evidence_ids: set[str],
        retrieved_chunks_count: int,
        correlation_id: str | None = None,
    ) -> tuple[str, list[AdvisorRecommendation], GuardrailDecision]:
        """Validate advisor response for leaks, citations, and pricing claims."""
        safe_ans, safe_recs, decision = self.output_guard.evaluate_advisor_output(
            answer=answer,
            recommendations=recommendations,
            valid_evidence_ids=valid_evidence_ids,
            retrieved_chunks_count=retrieved_chunks_count,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        return safe_ans, safe_recs, decision

    def validate_architecture(
        self,
        design: DesignDocument,
        *,
        title: str = "",
        summary: str = "",
        assumptions: list[str] | None = None,
        architecture_ir: ArchitectureIR | None = None,
        allowed_slugs: set[str] | None = None,
        validation_result: ValidationResult | None = None,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Run architecture-specific security and reliability checks."""
        decision = self.architecture_guard.evaluate(
            design,
            title=title,
            summary=summary,
            assumptions=assumptions,
            architecture_ir=architecture_ir,
            allowed_slugs=allowed_slugs,
            validation_result=validation_result,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        return decision

    def evaluate_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        schema: type[BaseModel] | None = None,
        user_approved: bool = False,
        initiated_by_llm: bool = False,
        correlation_id: str | None = None,
        raise_on_block: bool = True,
    ) -> GuardrailDecision:
        """Evaluate a tool/action call against allowlist and boundary policies."""
        decision = self.tool_guard.evaluate_tool_call(
            tool_name,
            arguments=arguments,
            schema=schema,
            user_approved=user_approved,
            initiated_by_llm=initiated_by_llm,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        if raise_on_block:
            if decision.action == GuardrailAction.REQUIRE_APPROVAL:
                raise GuardrailApprovalRequiredError(decision)
            if not decision.allowed:
                raise GuardrailBlockedError(decision)
        return decision

    async def run_guarded_tool(
        self,
        tool_name: str,
        fn: Callable[[], Awaitable[T]],
        *,
        arguments: dict[str, Any] | None = None,
        schema: type[BaseModel] | None = None,
        user_approved: bool = False,
        initiated_by_llm: bool = False,
        timeout_seconds: float | None = None,
        correlation_id: str | None = None,
    ) -> tuple[T, GuardrailDecision]:
        """Authorize and execute a tool call with timeout enforcement."""
        result, decision = await self.tool_guard.run_guarded(
            tool_name,
            fn,
            arguments=arguments,
            schema=schema,
            user_approved=user_approved,
            initiated_by_llm=initiated_by_llm,
            timeout_seconds=timeout_seconds,
            correlation_id=correlation_id,
        )
        self.audit.record(decision)
        return result, decision

    @staticmethod
    def compile_report(
        *,
        correlation_id: str,
        decisions: list[GuardrailDecision],
        verified_facts_count: int = 0,
        assumptions_count: int = 0,
        recommendations_count: int = 0,
        retry_count: int = 0,
    ) -> GuardrailReport:
        """Aggregate multiple stage decisions into a user-safe GuardrailReport."""
        safe_findings: list[GuardrailSafeFinding] = []
        stages: list[GuardrailStage] = []
        sanitized = False
        status = GuardrailAction.ALLOW

        for d in decisions:
            if d.affected_stage not in stages:
                stages.append(d.affected_stage)
            if d.action == GuardrailAction.BLOCK:
                status = GuardrailAction.BLOCK
            elif (
                d.action == GuardrailAction.REQUIRE_APPROVAL
                and status != GuardrailAction.BLOCK
            ):
                status = GuardrailAction.REQUIRE_APPROVAL
            elif d.action == GuardrailAction.SANITIZE:
                sanitized = True
                if status == GuardrailAction.ALLOW:
                    status = GuardrailAction.SANITIZE
            elif d.action == GuardrailAction.WARN and status == GuardrailAction.ALLOW:
                status = GuardrailAction.WARN

            for f in d.findings:
                safe_findings.append(
                    GuardrailSafeFinding(
                        category=f.category,
                        severity=f.severity,
                        action=f.action,
                        reason_code=f.reason_code,
                        message=f.user_safe_message,
                        stage=f.affected_stage,
                        evidence_ids=f.evidence_ids,
                        node_ids=f.node_ids,
                    )
                )

        warnings_count = sum(
            1
            for f in safe_findings
            if f.severity in (GuardrailSeverity.WARNING, GuardrailSeverity.INFO)
        )
        errors_count = sum(
            1
            for f in safe_findings
            if f.severity in (GuardrailSeverity.ERROR, GuardrailSeverity.BLOCKER)
        )
        return GuardrailReport(
            correlation_id=correlation_id,
            status=status,
            warnings_count=warnings_count,
            errors_count=errors_count,
            sanitized=sanitized,
            verified_facts_count=verified_facts_count,
            assumptions_count=assumptions_count,
            recommendations_count=recommendations_count,
            findings=safe_findings,
            stages_evaluated=stages,
            retry_count=retry_count,
        )


guardrails_engine = GuardrailPolicyEngine()
