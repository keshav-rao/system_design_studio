"""Unit tests for Phase 5 Anti-Pattern Validation Rules."""

from app.schemas.validator import (
    DesignDocument,
    DesignEdge,
    DesignNode,
    DesignRequirements,
)
from app.services.validator.rules import (
    no_dual_writes,
    no_overengineering,
    no_sync_chain,
    read_write_split,
)
from app.services.validator.validator_service import ValidatorService


class TestAntiPatternRules:
    """Tests for overengineering, sync chain, dual-write, and read-write split rules."""

    def test_overengineering_detected_on_low_scale(self) -> None:
        design = DesignDocument(
            title="Simple Blog System",
            summary="Low traffic blog",
            requirements=DesignRequirements(
                expected_qps=200,
                expected_users=2_000,
                data_durability_required=True,
                regions=1,
            ),
            nodes=[
                DesignNode(
                    id="kafka-stream",
                    slug="kafka",
                    category="streaming",
                    layer="async",
                    replicas=3,
                    protocols=["kafka"],
                    limits={},
                    config={},
                    label="Apache Kafka Platform",
                ),
                DesignNode(
                    id="pg-db",
                    slug="postgresql",
                    category="database",
                    layer="data",
                    replicas=1,
                    protocols=["sql"],
                    limits={},
                    config={},
                ),
            ],
            edges=[],
        )

        issues = no_overengineering.validate(design)
        assert len(issues) == 1
        assert issues[0].rule_id == "no-overengineering"
        assert "Overengineering detected" in issues[0].message
        assert issues[0].node_ids == ["kafka-stream"]

    def test_overengineering_not_triggered_on_high_scale(self) -> None:
        design = DesignDocument(
            title="High Throughput Stream",
            summary="Streaming platform",
            requirements=DesignRequirements(
                expected_qps=50_000,
                expected_users=500_000,
                data_durability_required=True,
                regions=2,
            ),
            nodes=[
                DesignNode(
                    id="kafka-stream",
                    slug="kafka",
                    category="streaming",
                    layer="async",
                    replicas=5,
                    protocols=["kafka"],
                    limits={},
                    config={},
                )
            ],
            edges=[],
        )

        issues = no_overengineering.validate(design)
        assert len(issues) == 0

    def test_sync_chain_detected(self) -> None:
        # Gateway -> SvcA -> SvcB -> SvcC -> DB (4 hops)
        design = DesignDocument(
            title="Deep Call Chain",
            summary="Cascading services",
            requirements=DesignRequirements(data_durability_required=True, regions=1),
            nodes=[
                DesignNode(
                    id="gw",
                    slug="kong",
                    category="gateway",
                    layer="gateway",
                    replicas=2,
                    protocols=["http"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="svcA",
                    slug="service-a",
                    category="compute",
                    layer="application",
                    replicas=2,
                    protocols=["http"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="svcB",
                    slug="service-b",
                    category="compute",
                    layer="application",
                    replicas=2,
                    protocols=["http"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="svcC",
                    slug="service-c",
                    category="compute",
                    layer="application",
                    replicas=2,
                    protocols=["http"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="db",
                    slug="postgresql",
                    category="database",
                    layer="data",
                    replicas=1,
                    protocols=["sql"],
                    limits={},
                    config={},
                ),
            ],
            edges=[
                DesignEdge(source_id="gw", target_id="svcA", protocol="http"),
                DesignEdge(source_id="svcA", target_id="svcB", protocol="http"),
                DesignEdge(source_id="svcB", target_id="svcC", protocol="http"),
                DesignEdge(source_id="svcC", target_id="db", protocol="sql"),
            ],
        )

        issues = no_sync_chain.validate(design)
        assert len(issues) == 1
        assert issues[0].rule_id == "no-sync-chain"
        assert "4 hops" in issues[0].message

    def test_dual_writes_detected(self) -> None:
        # App server writes directly to both Postgres and Redis
        design = DesignDocument(
            title="Dual Write App",
            summary="App writing to DB and Cache directly",
            requirements=DesignRequirements(data_durability_required=True, regions=1),
            nodes=[
                DesignNode(
                    id="app",
                    slug="fastapi",
                    category="compute",
                    layer="application",
                    replicas=2,
                    protocols=["http"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="db",
                    slug="postgresql",
                    category="database",
                    layer="data",
                    replicas=1,
                    protocols=["sql"],
                    limits={},
                    config={},
                ),
                DesignNode(
                    id="cache",
                    slug="redis",
                    category="cache",
                    layer="data",
                    replicas=2,
                    protocols=["resp"],
                    limits={},
                    config={},
                ),
            ],
            edges=[
                DesignEdge(source_id="app", target_id="db", protocol="sql"),
                DesignEdge(source_id="app", target_id="cache", protocol="resp"),
            ],
        )

        issues = no_dual_writes.validate(design)
        assert len(issues) == 1
        assert issues[0].rule_id == "no-dual-writes"
        assert "Dual-write hazard" in issues[0].message
        assert "app" in issues[0].node_ids

    def test_read_write_split_detected(self) -> None:
        # High scale 20k QPS but single DB replica
        design = DesignDocument(
            title="High Load Single DB",
            summary="Database without read replica under heavy load",
            requirements=DesignRequirements(
                expected_qps=20_000,
                expected_users=200_000,
                data_durability_required=True,
                regions=1,
            ),
            nodes=[
                DesignNode(
                    id="db",
                    slug="postgresql",
                    category="database",
                    layer="data",
                    replicas=1,
                    protocols=["sql"],
                    limits={},
                    config={},
                    label="PostgreSQL Primary",
                )
            ],
            edges=[],
        )

        issues = read_write_split.validate(design)
        assert len(issues) == 1
        assert issues[0].rule_id == "read-write-split"
        assert "has only 1 replica" in issues[0].message

    def test_validator_service_executes_all_seventeen_rules(self) -> None:
        service = ValidatorService()
        assert len(service.rule_ids) == 17
        assert "no-overengineering" in service.rule_ids
        assert "no-sync-chain" in service.rule_ids
        assert "no-dual-writes" in service.rule_ids
        assert "read-write-split" in service.rule_ids
