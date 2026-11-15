"""Pydantic v2 schemas for Decision Intelligence and ADRs.

Supports multi-criteria candidate evaluation, trade-off scoring,
hard constraint pruning, and export to markdown/JSON.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.planner import EvidenceLink


class DecisionStatus(StrEnum):
    """Lifecycle state of an architectural decision."""

    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class DecisionPriority(StrEnum):
    """Urgency or criticality of an architectural decision."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CriteriaScore(BaseModel):
    """Quantitative evaluation for one specific architectural criterion."""

    model_config = ConfigDict(extra="ignore")

    criterion: str = Field(..., description="Criterion name")
    raw_score: float = Field(..., ge=0.0, le=10.0, description="Score 0.0 to 10.0")
    weight: float = Field(..., ge=0.0, le=1.0, description="Criterion weight")
    weighted_score: float = Field(..., description="raw_score * weight")
    justification: str = Field(..., description="Technical justification")


class EvaluatedCandidate(BaseModel):
    """Evaluation breakdown for a technology candidate."""

    model_config = ConfigDict(extra="ignore")

    slug: str = Field(..., description="Catalog slug")
    name: str = Field(..., description="Display name")
    is_feasible: bool = Field(default=True, description="Passed hard filters")
    elimination_reason: str | None = Field(
        default=None, description="Reason if eliminated"
    )
    scores: list[CriteriaScore] = Field(default_factory=list)
    total_score: float = Field(default=0.0, ge=0.0)
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)


class DecisionContext(BaseModel):
    """Workload context and requirements driving a decision."""

    model_config = ConfigDict(extra="ignore")

    problem_statement: str = Field(
        ..., min_length=5, description="What problem is being solved"
    )
    requirement_ids: list[str] = Field(
        default_factory=list, description="Referenced requirement IDs"
    )
    target_qps: float = Field(
        default=100.0, ge=0.0, description="Target QPS for this component"
    )
    max_latency_ms: float | None = Field(default=None, ge=0.1)
    durability_required: bool = Field(default=True)
    strict_consistency_required: bool = Field(default=False)
    budget_tier: str = Field(default="moderate")


class ArchitectureDecisionRecord(BaseModel):
    """Formal Architecture Decision Record (ADR)."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., description="Unique ADR ID (e.g. ADR-001)")
    title: str = Field(..., min_length=3, description="Decision title")
    status: DecisionStatus = Field(default=DecisionStatus.ACCEPTED)
    category: str = Field(..., description="Component category")
    context: DecisionContext
    selected_candidate: str = Field(..., description="Chosen slug")
    selected_candidate_name: str = Field(..., description="Chosen name")
    evaluated_candidates: list[EvaluatedCandidate] = Field(..., min_length=1)
    rationale: str = Field(..., min_length=10)
    consequences: list[str] = Field(..., min_length=1)
    evidence_links: list[EvidenceLink] = Field(default_factory=list)

    def to_markdown(self) -> str:
        """Renders the ADR as clean, formatted GitHub Flavored Markdown."""
        lines = [
            f"# {self.id}: {self.title}",
            "",
            f"**Status**: {self.status.value.upper()}  ",
            f"**Category**: {self.category}  ",
            (
                f"**Selected Technology**: {self.selected_candidate_name} "
                f"(`{self.selected_candidate}`)"
            ),
            "",
            "## Context & Requirements",
            self.context.problem_statement,
            "",
            f"- **Target Throughput**: {self.context.target_qps:,.0f} QPS",
            (
                f"- **Durability Required**: "
                f"{'Yes' if self.context.durability_required else 'No'}"
            ),
            (
                f"- **Strict Consistency**: "
                f"{'Yes' if self.context.strict_consistency_required else 'No'}"
            ),
            f"- **Budget Tier**: {self.context.budget_tier.capitalize()}",
        ]

        if self.context.requirement_ids:
            reqs = ", ".join(self.context.requirement_ids)
            lines.append(f"- **Requirements Addressed**: {reqs}")

        lines.extend(
            [
                "",
                "## Decision",
                (
                    f"We select **{self.selected_candidate_name}** "
                    f"because {self.rationale}"
                ),
                "",
                "## Alternatives Considered & Multi-Criteria Evaluation",
                "",
                "| Candidate | Feasible? | Total Score | Key Trade-Off |",
                "|---|:---:|:---:|---|",
            ]
        )

        for c in self.evaluated_candidates:
            reason = c.elimination_reason or "disqualified"
            feasible_str = "Yes" if c.is_feasible else f"No ({reason})"
            score_str = f"{c.total_score:.2f} / 10.0" if c.is_feasible else "N/A"
            tradeoff = (
                c.pros[0]
                if c.pros
                else (c.cons[0] if c.cons else "Standard alternative")
            )
            row = (
                f"| **{c.name}** (`{c.slug}`) | "
                f"{feasible_str} | {score_str} | {tradeoff} |"
            )
            lines.append(row)

        lines.extend(["", "## Consequences & Operational Impact"])
        for consequence in self.consequences:
            lines.append(f"- {consequence}")

        if self.evidence_links:
            lines.extend(["", "## Grounding Evidence Citations"])
            for ev in self.evidence_links:
                lines.append(
                    f'- **{ev.source_title}** [{ev.collection}]: "{ev.snippet.strip()}"'
                )

        return "\n".join(lines)
