"""ADR Service: formats, tracks, grounds, and exports Architecture Decision Records.

Correlates decisions with canonical ArchitectureIR components, attaches Qdrant
grounding citations, and generates unified markdown documentation packages.
"""

from __future__ import annotations

import logging

from app.schemas.architecture_ir import ArchitectureIR
from app.schemas.decision import ArchitectureDecisionRecord, DecisionContext
from app.schemas.planner import EvidenceLink
from app.services.intelligence.decision_engine import DecisionEngine

logger = logging.getLogger(__name__)


class ADRService:
    """Orchestrates creation, linking, and export of Architecture Decision Records."""

    def __init__(self, decision_engine: DecisionEngine | None = None) -> None:
        self.decision_engine = decision_engine or DecisionEngine()

    def generate_adrs_for_architecture(
        self,
        architecture: ArchitectureIR,
        evidence_pool: list[EvidenceLink] | None = None,
    ) -> list[ArchitectureDecisionRecord]:
        """Automatically synthesizes ADRs for major component tiers."""
        evidence_pool = evidence_pool or []
        adrs: list[ArchitectureDecisionRecord] = []
        counter = 1

        # 1. Database Tier Decision
        has_db = any(
            c.layer.value == "data" and c.category == "database"
            for c in architecture.components
        )
        if has_db:
            context = DecisionContext(
                problem_statement=(
                    "Select primary persistence engine satisfying "
                    "workload volume and consistency SLAs."
                ),
                requirement_ids=["REQ-PERSISTENCE"],
                target_qps=float(architecture.requirements.expected_qps or 500),
                durability_required=architecture.requirements.data_durability_required,
                strict_consistency_required=True,
            )
            adr_db = self.decision_engine.evaluate_database(
                context, adr_id=f"ADR-{counter:03d}"
            )
            adr_db.evidence_links = [
                ev
                for ev in evidence_pool
                if any(
                    term in ev.snippet.lower() or term in ev.collection.lower()
                    for term in ("database", "sql", "acid")
                )
            ][:3]
            adrs.append(adr_db)
            counter += 1

        # 2. Async Messaging Tier Decision
        has_queue = any(
            c.layer.value == "async" or c.category in ("queue", "streaming")
            for c in architecture.components
        )
        if has_queue:
            context = DecisionContext(
                problem_statement=(
                    "Select asynchronous communication platform to "
                    "decouple ingest from background tasks."
                ),
                requirement_ids=["REQ-ASYNC"],
                target_qps=float(architecture.requirements.expected_qps or 500),
                durability_required=False,
            )
            adr_queue = self.decision_engine.evaluate_message_broker(
                context, adr_id=f"ADR-{counter:03d}"
            )
            adr_queue.evidence_links = [
                ev
                for ev in evidence_pool
                if any(
                    term in ev.snippet.lower() or term in ev.collection.lower()
                    for term in ("queue", "kafka", "stream")
                )
            ][:3]
            adrs.append(adr_queue)
            counter += 1

        # Correlate ADR IDs back onto the architecture components
        self.link_adrs_to_ir(architecture, adrs)

        return adrs

    @staticmethod
    def link_adrs_to_ir(
        architecture: ArchitectureIR, adrs: list[ArchitectureDecisionRecord]
    ) -> None:
        """Links generated ADR IDs onto corresponding IRComponent instances."""
        adr_by_category = {adr.category: adr.id for adr in adrs}
        for comp in architecture.components:
            if comp.category in adr_by_category:
                comp.decision_id = adr_by_category[comp.category]

    @staticmethod
    def compile_full_adr_document(
        adrs: list[ArchitectureDecisionRecord],
        architecture_title: str = "System Design",
    ) -> str:
        """Assembles all ADRs into a unified markdown specification document."""
        sections = [
            f"# Architecture Decision Log: {architecture_title}",
            "",
            "> This document contains formal, evidence-backed Architecture "
            "Decision Records (ADRs) evaluating technology trade-offs, "
            "hard constraint eliminations, and architectural consequences.",
            "",
            "## Summary Table of Decisions",
            "",
            "| ADR ID | Decision Title | Selected Technology | Status |",
            "|---|---|---|:---:|",
        ]

        for adr in adrs:
            row = (
                f"| **{adr.id}** | {adr.title} | "
                f"`{adr.selected_candidate}` ({adr.selected_candidate_name}) | "
                f"`{adr.status.value}` |"
            )
            sections.append(row)

        sections.append("\n---\n")

        for adr in adrs:
            sections.append(adr.to_markdown())
            sections.append("\n---\n")

        return "\n".join(sections)
