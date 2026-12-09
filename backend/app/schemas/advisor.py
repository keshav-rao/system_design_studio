"""Pydantic v2 schemas for project-context-aware RAG advisor & memory."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.guardrails import GuardrailReport
from app.schemas.planner import EvidenceLink


class AdvisorRecommendation(BaseModel):
    """Structured architectural recommendation grounded in project context and RAG."""

    topic: str = Field(..., description="Architectural topic (e.g. Caching Strategy)")
    method: str = Field(..., description="Recommended concrete method or pattern")
    fit_reason: str = Field(
        ..., description="Why this method fits the project's scale, stack, and NFRs"
    )
    tradeoffs: list[str] = Field(default_factory=list)
    implementation_notes: list[str] = Field(default_factory=list)


class AdvisorAskRequest(BaseModel):
    """User query against a project's architecture context and RAG memory."""

    query: str = Field(..., min_length=2, max_length=4000)
    design_version: int | None = Field(
        default=None, description="Optional specific design version; defaults to latest"
    )
    limit: int = Field(default=6, ge=1, le=20)
    include_history: bool = Field(
        default=True, description="Include prior project memory turns in context"
    )


class AdvisorMemoryEntryResponse(BaseModel):
    """One persisted project memory Q&A turn."""

    id: uuid.UUID
    project_id: uuid.UUID
    query: str
    intent: str
    answer: str
    recommendations: list[AdvisorRecommendation] = Field(default_factory=list)
    citations: list[EvidenceLink] = Field(default_factory=list)
    created_at: datetime


class AdvisorAskResponse(BaseModel):
    """Context-aware RAG answer with structured recommendations and citations."""

    project_id: uuid.UUID
    query: str
    detected_intents: list[str]
    project_context_summary: str
    memory_turns_used: int = 0
    answer: str
    recommendations: list[AdvisorRecommendation] = Field(default_factory=list)
    citations: list[EvidenceLink] = Field(default_factory=list)
    retrieval_mode: str = "rag_project_memory"
    entry_id: uuid.UUID | None = None
    guardrail_report: GuardrailReport | None = None


class AdvisorMemoryResponse(BaseModel):
    """Full memory state for a project."""

    project_id: uuid.UUID
    project_context_summary: str
    entries: list[AdvisorMemoryEntryResponse] = Field(default_factory=list)
