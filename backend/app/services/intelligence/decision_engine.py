"""Deterministic Decision Engine for architectural technology selection.

Performs:
1. Hard constraint elimination (disqualifies incompatible technologies).
2. Multi-criteria weighted scoring (latency, throughput, ops complexity, cost).
3. Formulation of Architecture Decision Records (ADRs).
"""

from __future__ import annotations

import logging
from typing import Any

from app.schemas.decision import (
    ArchitectureDecisionRecord,
    CriteriaScore,
    DecisionContext,
    DecisionStatus,
    EvaluatedCandidate,
)

logger = logging.getLogger(__name__)

DEFAULT_WEIGHTS = {
    "latency": 0.25,
    "scalability": 0.30,
    "ops_simplicity": 0.25,
    "cost_efficiency": 0.20,
}


class DecisionEngine:
    """Evaluates architectural trade-offs deterministically."""

    def __init__(self, custom_weights: dict[str, float] | None = None) -> None:
        self.weights = custom_weights or DEFAULT_WEIGHTS

    def evaluate_database(
        self, context: DecisionContext, adr_id: str = "ADR-001"
    ) -> ArchitectureDecisionRecord:
        """Selects appropriate database technology (SQL vs NoSQL vs NewSQL)."""
        candidates_raw: list[dict[str, Any]] = [
            {
                "slug": "postgresql",
                "name": "PostgreSQL Relational Database",
                "is_relational": True,
                "supports_acid": True,
                "max_qps": 20000.0,
                "base_latency_ms": 10.0,
                "ops_simplicity": 8.0,
                "cost_efficiency": 8.5,
                "pros": [
                    "Strong ACID guarantees and mature SQL ecosystem",
                    "Rich data modeling with JSONB support and robust indexing",
                ],
                "cons": [
                    "Vertical write scaling ceiling without sharding",
                    "Requires connection pooling at high concurrency",
                ],
            },
            {
                "slug": "mongodb",
                "name": "MongoDB Document Database",
                "is_relational": False,
                "supports_acid": False,
                "max_qps": 40000.0,
                "base_latency_ms": 6.0,
                "ops_simplicity": 7.5,
                "cost_efficiency": 7.5,
                "pros": [
                    "Dynamic schema flexibility and native horizontal sharding",
                    "High write throughput for unstructured documents",
                ],
                "cons": [
                    "Weaker multi-document transactional guarantees",
                    "Higher memory working set footprint",
                ],
            },
            {
                "slug": "cockroachdb",
                "name": "CockroachDB Distributed SQL",
                "is_relational": True,
                "supports_acid": True,
                "max_qps": 100000.0,
                "base_latency_ms": 25.0,
                "ops_simplicity": 6.0,
                "cost_efficiency": 5.5,
                "pros": [
                    "Horizontal scale-out with multi-region serializable transactions",
                    "Automated rebalancing and zero-downtime rolling upgrades",
                ],
                "cons": [
                    "Consensus latency penalty (Raft round-trips on writes)",
                    "Significantly higher operational resource cost",
                ],
            },
        ]

        evaluated: list[EvaluatedCandidate] = []
        for c in candidates_raw:
            is_feasible = True
            elim_reason = None

            # Hard Elimination 1: Strict consistency requirement
            if context.strict_consistency_required and not c["supports_acid"]:
                is_feasible = False
                elim_reason = "Lacks ACID transactional guarantees required"

            # Hard Elimination 2: Throughput ceiling without clustering
            if context.target_qps > 30000 and c["slug"] == "postgresql":
                is_feasible = False
                elim_reason = (
                    f"Target throughput ({context.target_qps:,.0f} QPS) "
                    f"exceeds single-instance PostgreSQL limits"
                )

            scores: list[CriteriaScore] = []
            total_score = 0.0

            if is_feasible:
                # 1. Latency score (shorter is better)
                lat_score = max(0.0, min(10.0, 10.0 - (c["base_latency_ms"] / 5.0)))
                w_lat = self.weights.get("latency", 0.25)
                scores.append(
                    CriteriaScore(
                        criterion="latency",
                        raw_score=lat_score,
                        weight=w_lat,
                        weighted_score=lat_score * w_lat,
                        justification=f"Baseline P95 ~{c['base_latency_ms']}ms",
                    )
                )

                # 2. Scalability score
                scale_score = min(10.0, (c["max_qps"] / 20000.0) * 5.0)
                w_scale = self.weights.get("scalability", 0.30)
                scores.append(
                    CriteriaScore(
                        criterion="scalability",
                        raw_score=scale_score,
                        weight=w_scale,
                        weighted_score=scale_score * w_scale,
                        justification=f"Max throughput ~{c['max_qps']:,.0f} QPS",
                    )
                )

                # 3. Ops simplicity
                ops_score = c["ops_simplicity"]
                w_ops = self.weights.get("ops_simplicity", 0.25)
                scores.append(
                    CriteriaScore(
                        criterion="ops_simplicity",
                        raw_score=ops_score,
                        weight=w_ops,
                        weighted_score=ops_score * w_ops,
                        justification="Operational maturity and ecosystem support",
                    )
                )

                # 4. Cost efficiency
                cost_score = c["cost_efficiency"]
                w_cost = self.weights.get("cost_efficiency", 0.20)
                scores.append(
                    CriteriaScore(
                        criterion="cost_efficiency",
                        raw_score=cost_score,
                        weight=w_cost,
                        weighted_score=cost_score * w_cost,
                        justification="Infrastructure compute and storage footprint",
                    )
                )

                total_score = sum(s.weighted_score for s in scores)

            evaluated.append(
                EvaluatedCandidate(
                    slug=c["slug"],
                    name=c["name"],
                    is_feasible=is_feasible,
                    elimination_reason=elim_reason,
                    scores=scores,
                    total_score=round(total_score, 2),
                    pros=c["pros"],
                    cons=c["cons"],
                )
            )

        feasible = [c for c in evaluated if c.is_feasible]
        chosen = (
            max(feasible, key=lambda c: c.total_score) if feasible else evaluated[0]
        )

        rationale = (
            f"it achieved highest composite score ({chosen.total_score:.2f}/10.0) "
            f"balancing operational simplicity with workload targets."
        )

        consequences = [
            f"Tune connection limits for >{context.target_qps:,.0f} QPS.",
            f"Primary persistence tier standardizes on {chosen.name}.",
            "Read-heavy paths should be offloaded to in-memory cache.",
        ]

        return ArchitectureDecisionRecord(
            id=adr_id,
            title="Database Tier Selection",
            status=DecisionStatus.ACCEPTED,
            category="database",
            context=context,
            selected_candidate=chosen.slug,
            selected_candidate_name=chosen.name,
            evaluated_candidates=evaluated,
            rationale=rationale,
            consequences=consequences,
        )

    def evaluate_message_broker(
        self, context: DecisionContext, adr_id: str = "ADR-003"
    ) -> ArchitectureDecisionRecord:
        """Evaluates asynchronous messaging: Kafka vs RabbitMQ vs Redis Pub/Sub."""
        candidates_raw: list[dict[str, Any]] = [
            {
                "slug": "apache-kafka",
                "name": "Apache Kafka Event Streaming Platform",
                "supports_replay": True,
                "supports_streaming": True,
                "max_throughput_qps": 500000.0,
                "ops_simplicity": 4.5,
                "cost_efficiency": 5.0,
                "pros": [
                    "Durable append-only event log with replay capability",
                    "Massive horizontal partition scalability for consumers",
                ],
                "cons": [
                    "High operational complexity (KRaft, partition management)",
                    "Substantial cluster memory and broker overhead",
                ],
            },
            {
                "slug": "rabbitmq",
                "name": "RabbitMQ Message Broker",
                "supports_replay": False,
                "supports_streaming": False,
                "max_throughput_qps": 50000.0,
                "ops_simplicity": 7.5,
                "cost_efficiency": 7.5,
                "pros": [
                    "Flexible exchange and queue routing topologies",
                    "Lightweight message delivery acknowledgments and priority queues",
                ],
                "cons": [
                    "Not designed for historic message replay or unbounded backlogs",
                    "Memory pressure under sustained consumer lag",
                ],
            },
            {
                "slug": "redis-pubsub",
                "name": "Redis Pub/Sub & Task Worker Broker",
                "supports_replay": False,
                "supports_streaming": False,
                "max_throughput_qps": 80000.0,
                "ops_simplicity": 9.0,
                "cost_efficiency": 9.0,
                "pros": [
                    "Zero extra infrastructure if Redis is already used for caching",
                    "Ultra-low sub-millisecond dispatch latency",
                ],
                "cons": [
                    "At-most-once delivery semantics for standard pub/sub",
                    "Memory constrained to RAM allocation",
                ],
            },
        ]

        evaluated: list[EvaluatedCandidate] = []
        for c in candidates_raw:
            is_feasible = True
            elim_reason = None

            # Low throughput overengineering check
            if (
                context.target_qps < 1000
                and not context.durability_required
                and c["slug"] == "apache-kafka"
            ):
                is_feasible = False
                elim_reason = "Unjustified operational complexity for low workload"

            scores: list[CriteriaScore] = []
            total_score = 0.0

            if is_feasible:
                # Scalability score
                scale_score = min(10.0, (c["max_throughput_qps"] / 100000.0) * 5.0)
                scores.append(
                    CriteriaScore(
                        criterion="scalability",
                        raw_score=scale_score,
                        weight=0.35,
                        weighted_score=scale_score * 0.35,
                        justification=f"Peak ~{c['max_throughput_qps']:,.0f} QPS",
                    )
                )

                # Ops simplicity score
                ops_score = c["ops_simplicity"]
                scores.append(
                    CriteriaScore(
                        criterion="ops_simplicity",
                        raw_score=ops_score,
                        weight=0.35,
                        weighted_score=ops_score * 0.35,
                        justification="Ease of operation and cluster maintenance",
                    )
                )

                # Cost score
                cost_score = c["cost_efficiency"]
                scores.append(
                    CriteriaScore(
                        criterion="cost_efficiency",
                        raw_score=cost_score,
                        weight=0.30,
                        weighted_score=cost_score * 0.30,
                        justification="Resource overhead and hosting cost",
                    )
                )

                total_score = sum(s.weighted_score for s in scores)

            evaluated.append(
                EvaluatedCandidate(
                    slug=c["slug"],
                    name=c["name"],
                    is_feasible=is_feasible,
                    elimination_reason=elim_reason,
                    scores=scores,
                    total_score=round(total_score, 2),
                    pros=c["pros"],
                    cons=c["cons"],
                )
            )

        feasible = [c for c in evaluated if c.is_feasible]
        chosen = (
            max(feasible, key=lambda c: c.total_score) if feasible else evaluated[0]
        )

        target_str = f"{context.target_qps:,.0f} QPS"
        rationale = (
            f"it provides optimal fit for the workload ({target_str}) "
            f"while minimizing unnecessary operational overhead."
        )

        consequences = [
            f"Asynchronous workflows will utilize {chosen.name}.",
            "Consumer lagging and dead-letter queues must be monitored.",
        ]

        return ArchitectureDecisionRecord(
            id=adr_id,
            title="Asynchronous Messaging & Queue Selection",
            status=DecisionStatus.ACCEPTED,
            category="queue",
            context=context,
            selected_candidate=chosen.slug,
            selected_candidate_name=chosen.name,
            evaluated_candidates=evaluated,
            rationale=rationale,
            consequences=consequences,
        )
