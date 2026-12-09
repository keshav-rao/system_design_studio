"""Typed Pydantic v2 schemas and enums for the centralized AI Guardrails Layer."""

from __future__ import annotations

import uuid
from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, Field


class GuardrailAction(StrEnum):
    """Decision action emitted by a guardrail evaluation."""

    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"
    SANITIZE = "sanitize"
    REQUIRE_APPROVAL = "require_approval"


class GuardrailSeverity(StrEnum):
    """Severity classification for guardrail findings."""

    BLOCKER = "blocker"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class GuardrailStage(StrEnum):
    """Pipeline stage where a guardrail evaluation occurred."""

    INPUT = "input"
    REQUIREMENTS = "requirements"
    RAG_INGESTION = "rag_ingestion"
    RAG_CONTEXT = "rag_context"
    PROMPT_CONSTRUCTION = "prompt_construction"
    LLM_OUTPUT = "llm_output"
    IR_COMPILATION = "ir_compilation"
    ARCHITECTURE_VALIDATION = "architecture_validation"
    ADVISOR_RESPONSE = "advisor_response"
    TOOL_EXECUTION = "tool_execution"
    FINAL_RESPONSE = "final_response"


class GuardrailCategory(StrEnum):
    """Security and reliability category of a guardrail finding."""

    PROMPT_INJECTION = "prompt_injection"
    SYSTEM_PROMPT_EXTRACTION = "system_prompt_extraction"
    INSTRUCTION_OVERRIDE = "instruction_override"
    SECRET_EXPOSURE = "secret_exposure"
    CODE_EXECUTION = "code_execution"
    INPUT_MALFORMED = "input_malformed"
    OUT_OF_SCOPE = "out_of_scope"
    RAG_INJECTION = "rag_injection"
    OUTPUT_SCHEMA = "output_schema"
    HALLUCINATION_CITATION = "hallucination_citation"
    PRICING_CLAIM = "pricing_claim"
    ARCHITECTURE_SAFETY = "architecture_safety"
    TOOL_BOUNDARY = "tool_boundary"
    RESOURCE_ABUSE = "resource_abuse"
    POLICY_COMPLIANCE = "policy_compliance"


class TrustTier(IntEnum):
    """Explicit 5-tier instruction trust hierarchy (lowest number = highest trust)."""

    APPLICATION_SECURITY_POLICY = 1
    TRUSTED_SYSTEM_INSTRUCTION = 2
    DEVELOPER_WORKFLOW_INSTRUCTION = 3
    USER_REQUIREMENTS = 4
    UNTRUSTED_RETRIEVED_DATA = 5


class GuardrailFinding(BaseModel):
    """A single finding produced during a guardrail check."""

    category: GuardrailCategory
    severity: GuardrailSeverity
    action: GuardrailAction
    reason_code: str = Field(..., min_length=2)
    user_safe_message: str = Field(..., min_length=1)
    internal_details: str = Field(default="")
    affected_stage: GuardrailStage
    evidence_ids: list[str] = Field(default_factory=list)
    node_ids: list[str] = Field(default_factory=list)
    field_path: str | None = Field(default=None)


class GuardrailDecision(BaseModel):
    """Structured decision returned by every guardrail evaluation."""

    allowed: bool
    action: GuardrailAction
    category: GuardrailCategory
    severity: GuardrailSeverity
    reason_code: str = Field(..., min_length=2)
    user_safe_message: str = Field(..., min_length=1)
    internal_details: str = Field(default="")
    affected_stage: GuardrailStage
    evidence_ids: list[str] = Field(default_factory=list)
    findings: list[GuardrailFinding] = Field(default_factory=list)
    sanitized_text: str | None = Field(default=None)
    correlation_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    latency_ms: float = Field(default=0.0, ge=0.0)
    retry_count: int = Field(default=0, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_user_safe_error(self) -> dict[str, Any]:
        """Serialize a user-safe rejection payload without internal details."""
        return {
            "error": "guardrail_blocked",
            "action": self.action.value,
            "category": self.category.value,
            "severity": self.severity.value,
            "reason_code": self.reason_code,
            "message": self.user_safe_message,
            "stage": self.affected_stage.value,
            "correlation_id": self.correlation_id,
        }


class GuardrailSafeFinding(BaseModel):
    """Redacted, user-safe projection of a GuardrailFinding for API responses."""

    category: GuardrailCategory
    severity: GuardrailSeverity
    action: GuardrailAction
    reason_code: str
    message: str
    stage: GuardrailStage
    evidence_ids: list[str] = Field(default_factory=list)
    node_ids: list[str] = Field(default_factory=list)


class GuardrailReport(BaseModel):
    """User-safe guardrail execution summary attached to workflow outputs."""

    correlation_id: str
    status: GuardrailAction = GuardrailAction.ALLOW
    warnings_count: int = 0
    errors_count: int = 0
    sanitized: bool = False
    verified_facts_count: int = 0
    assumptions_count: int = 0
    recommendations_count: int = 0
    findings: list[GuardrailSafeFinding] = Field(default_factory=list)
    stages_evaluated: list[GuardrailStage] = Field(default_factory=list)
    retry_count: int = 0


class GuardrailPolicyConfig(BaseModel):
    """Runtime-configurable policy limits for the guardrails engine."""

    enabled: bool = True
    max_input_chars: int = 16000
    max_input_tokens: int = 4000
    max_discovery_context_chars: int = 12000
    max_output_chars: int = 65536
    max_output_tokens: int = 4096
    max_rag_chunks: int = 8
    max_rag_chunk_chars: int = 2000
    max_rag_context_chars: int = 12000
    max_retries: int = 2
    llm_timeout_seconds: float = 120.0
    max_concurrent_generations: int = 8
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60
    max_ingest_content_chars: int = 500000
    max_upload_bytes: int = 10_485_760
    max_pdf_pages: int = 150
    strict_rag_quarantine: bool = False
    audit_log_enabled: bool = True

    @classmethod
    def from_settings(cls) -> GuardrailPolicyConfig:
        """Build policy config from application settings."""
        from app.core.config import settings

        return cls(
            enabled=settings.GUARDRAILS_ENABLED,
            max_input_chars=settings.GUARDRAIL_MAX_INPUT_CHARS,
            max_input_tokens=settings.GUARDRAIL_MAX_INPUT_TOKENS,
            max_discovery_context_chars=settings.GUARDRAIL_MAX_DISCOVERY_CONTEXT_CHARS,
            max_output_chars=settings.GUARDRAIL_MAX_OUTPUT_CHARS,
            max_output_tokens=settings.GUARDRAIL_MAX_OUTPUT_TOKENS,
            max_rag_chunks=settings.GUARDRAIL_MAX_RAG_CHUNKS,
            max_rag_chunk_chars=settings.GUARDRAIL_MAX_RAG_CHUNK_CHARS,
            max_rag_context_chars=settings.GUARDRAIL_MAX_RAG_CONTEXT_CHARS,
            max_retries=settings.GUARDRAIL_MAX_RETRIES,
            llm_timeout_seconds=settings.GUARDRAIL_LLM_TIMEOUT_SECONDS,
            max_concurrent_generations=settings.GUARDRAIL_MAX_CONCURRENT_GENERATIONS,
            rate_limit_requests=settings.GUARDRAIL_RATE_LIMIT_REQUESTS,
            rate_limit_window_seconds=settings.GUARDRAIL_RATE_LIMIT_WINDOW_SECONDS,
            max_ingest_content_chars=settings.GUARDRAIL_MAX_INGEST_CONTENT_CHARS,
            max_upload_bytes=settings.GUARDRAIL_MAX_UPLOAD_BYTES,
            max_pdf_pages=settings.GUARDRAIL_MAX_PDF_PAGES,
            strict_rag_quarantine=settings.GUARDRAIL_STRICT_RAG_QUARANTINE,
            audit_log_enabled=settings.GUARDRAIL_AUDIT_LOG_ENABLED,
        )
