"""Tests for Decision Engine, trade-off scoring, and ADR Service.

Verifies:
1. Hard constraint elimination (strict consistency, throughput thresholds).
2. Multi-criteria weighted scoring across candidates.
3. Automated ADR generation and linking to canonical ArchitectureIR.
4. Clean Markdown generation for Architecture Decision Records.
"""

from app.schemas.decision import DecisionContext, DecisionStatus
from app.schemas.planner import EvidenceLink
from app.services.intelligence.adr_service import ADRService
from app.services.intelligence.decision_engine import DecisionEngine
from tests.test_architecture_ir import sample_architecture_ir


class TestDecisionEngine:
    """Tests deterministic evaluation of databases, message brokers, and ADRs."""

    def test_database_evaluation_strict_consistency(self) -> None:
        """Strict consistency must eliminate non-ACID stores and pick PostgreSQL."""
        engine = DecisionEngine()
        context = DecisionContext(
            problem_statement="Persist user financial accounts and transactions.",
            requirement_ids=["REQ-ACID-01"],
            target_qps=5000.0,
            durability_required=True,
            strict_consistency_required=True,
        )

        adr = engine.evaluate_database(context, adr_id="ADR-001")

        assert adr.id == "ADR-001"
        assert adr.status == DecisionStatus.ACCEPTED
        assert adr.selected_candidate == "postgresql"

        # Check candidate breakdown
        candidates_by_slug = {c.slug: c for c in adr.evaluated_candidates}

        # MongoDB must be eliminated due to lack of ACID
        assert candidates_by_slug["mongodb"].is_feasible is False
        assert "Lacks ACID" in (candidates_by_slug["mongodb"].elimination_reason or "")

        # PostgreSQL must be feasible and highest scored
        assert candidates_by_slug["postgresql"].is_feasible is True
        score_pg = candidates_by_slug["postgresql"].total_score
        score_cr = candidates_by_slug["cockroachdb"].total_score
        assert score_pg > score_cr

    def test_database_evaluation_extreme_throughput(self) -> None:
        """High throughput (>30k QPS) must eliminate single-instance PostgreSQL."""
        engine = DecisionEngine()
        context = DecisionContext(
            problem_statement="Store massive sensor telemetry metrics.",
            requirement_ids=["REQ-IOT-01"],
            target_qps=50000.0,
            durability_required=True,
            strict_consistency_required=False,
        )

        adr = engine.evaluate_database(context, adr_id="ADR-002")

        candidates_by_slug = {c.slug: c for c in adr.evaluated_candidates}
        # PostgreSQL eliminated due to QPS threshold
        assert candidates_by_slug["postgresql"].is_feasible is False
        assert "exceeds single-instance" in (
            candidates_by_slug["postgresql"].elimination_reason or ""
        )

        # CockroachDB or MongoDB should be chosen
        assert adr.selected_candidate in ("cockroachdb", "mongodb")

    def test_message_broker_overengineering_prevention(self) -> None:
        """Low QPS workloads without durable streaming must not pick Apache Kafka."""
        engine = DecisionEngine()
        context = DecisionContext(
            problem_statement="Dispatch simple user welcome emails asynchronously.",
            requirement_ids=["REQ-EMAIL-01"],
            target_qps=50.0,
            durability_required=False,
        )

        adr = engine.evaluate_message_broker(context, adr_id="ADR-003")

        candidates_by_slug = {c.slug: c for c in adr.evaluated_candidates}

        # Kafka should be eliminated as overengineering
        assert candidates_by_slug["apache-kafka"].is_feasible is False
        assert "Unjustified operational complexity" in (
            candidates_by_slug["apache-kafka"].elimination_reason or ""
        )

        # Lightweight alternative (RabbitMQ or Redis Pub/Sub) chosen
        assert adr.selected_candidate in ("rabbitmq", "redis-pubsub")

    def test_adr_markdown_rendering(self) -> None:
        """Verifies clean GitHub Flavored Markdown generation from an ADR."""
        engine = DecisionEngine()
        context = DecisionContext(
            problem_statement="Select transactional database.",
            requirement_ids=["REQ-DATA-01"],
            target_qps=1500.0,
            durability_required=True,
            strict_consistency_required=True,
        )
        adr = engine.evaluate_database(context, adr_id="ADR-001")
        adr.evidence_links.append(
            EvidenceLink(
                source_title="PostgreSQL Documentation",
                collection="databases",
                snippet="PostgreSQL transactions are ACID compliant by default.",
            )
        )

        md = adr.to_markdown()

        assert "# ADR-001: Database Tier Selection" in md
        assert "**Selected Technology**: PostgreSQL Relational Database" in md
        assert "## Context & Requirements" in md
        assert "## Alternatives Considered & Multi-Criteria Evaluation" in md
        assert "PostgreSQL Documentation" in md
        assert "ACID compliant by default" in md

    def test_adr_service_architecture_synthesis(self) -> None:
        """Tests synthesizing and linking ADRs across an entire ArchitectureIR."""
        arch = sample_architecture_ir()
        evidence_pool = [
            EvidenceLink(
                source_title="Designing Data-Intensive Applications",
                collection="foundations",
                snippet="ACID transactions simplify application state logic.",
            ),
            EvidenceLink(
                source_title="Kafka: The Definitive Guide",
                collection="streaming",
                snippet="Partitioning allows scaling message consumption.",
            ),
        ]

        service = ADRService()
        adrs = service.generate_adrs_for_architecture(arch, evidence_pool=evidence_pool)

        assert len(adrs) >= 1
        db_adr = next(a for a in adrs if a.category == "database")
        assert db_adr.selected_candidate == "postgresql"

        # Verify linking back onto the ArchitectureIR component
        db_comp = arch.get_component("comp-db-01")
        assert db_comp is not None
        assert db_comp.decision_id == db_adr.id

        # Verify full documentation compilation
        doc = service.compile_full_adr_document(adrs, architecture_title=arch.title)
        assert "# Architecture Decision Log" in doc
        assert db_adr.id in doc
