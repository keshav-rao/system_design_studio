"""Unit tests for Workload Capacity Model and Multi-Cloud Pricing Engine."""

from app.schemas.capacity import WorkloadInput
from app.schemas.cost import CloudProvider
from app.schemas.validator import DesignNode
from app.services.cost.pricing_engine import calculate_cost_report
from app.services.simulation.capacity_model import (
    calculate_architecture_capacity,
    calculate_workload_metrics,
)


class TestCapacityAndPricingEngine:
    """Tests for Phase 5 capacity simulation and cloud pricing engine."""

    def test_workload_metrics_calculation(self) -> None:
        workload = WorkloadInput(
            registered_users=100_000,
            active_user_ratio=0.20,  # 20k DAU
            concurrency_ratio=0.10,  # 2k PCU
            actions_per_minute=12.0,  # 2k * 12 / 60 = 400 Peak RPS
            read_ratio=0.80,  # 320 Read RPS, 80 Write RPS
            cache_hit_rate=0.85,  # DB Read: 320 * 0.15 = 48 RPS
        )

        metrics = calculate_workload_metrics(workload)
        assert metrics.dau == 20_000
        assert metrics.peak_concurrent_users == 2_000
        assert metrics.peak_rps == 400.0
        assert metrics.read_rps == 320.0
        assert metrics.write_rps == 80.0
        assert metrics.db_read_rps == 48.0
        assert metrics.db_write_rps == 80.0
        assert metrics.working_set_memory_gb > 0.0
        assert metrics.monthly_egress_gb > 0.0
        assert metrics.monthly_requests > 0

    def test_capacity_report_generation(self) -> None:
        nodes = [
            DesignNode(
                id="gw-1",
                slug="kong",
                category="gateway",
                layer="gateway",
                replicas=2,
                protocols=["http"],
                limits={},
                config={},
            ),
            DesignNode(
                id="app-1",
                slug="fastapi",
                category="compute",
                layer="application",
                replicas=2,
                protocols=["http"],
                limits={},
                config={},
            ),
            DesignNode(
                id="cache-1",
                slug="redis",
                category="cache",
                layer="data",
                replicas=2,
                protocols=["resp"],
                limits={},
                config={},
            ),
            DesignNode(
                id="db-1",
                slug="postgresql",
                category="database",
                layer="data",
                replicas=2,
                protocols=["sql"],
                limits={},
                config={},
            ),
        ]

        workload = WorkloadInput(registered_users=50_000)
        report = calculate_architecture_capacity(nodes, workload)

        assert len(report.components) == 4
        assert report.total_recommended_vcpu > 0
        assert report.total_recommended_ram_gb > 0
        assert report.system_headroom_pct >= 0.0
        assert report.bottleneck_component_id is not None

    def test_cost_report_generation_aws(self) -> None:
        nodes = [
            DesignNode(
                id="app-1",
                slug="fastapi",
                category="compute",
                layer="application",
                replicas=4,
                protocols=["http"],
                limits={},
                config={},
            ),
            DesignNode(
                id="db-1",
                slug="postgresql",
                category="database",
                layer="data",
                replicas=2,
                protocols=["sql"],
                limits={},
                config={},
            ),
            DesignNode(
                id="cache-1",
                slug="redis",
                category="cache",
                layer="data",
                replicas=2,
                protocols=["resp"],
                limits={},
                config={},
            ),
        ]

        workload = WorkloadInput(registered_users=200_000)
        report = calculate_cost_report(nodes, workload, provider=CloudProvider.AWS)

        assert report.currency == "USD"
        assert report.selected_provider == "aws"
        assert report.monthly_total_usd > 0.0
        assert report.compute_total_usd > 0.0
        assert report.database_total_usd > 0.0
        assert report.cache_total_usd > 0.0
        assert report.egress_total_usd > 0.0
        assert len(report.items) == 3
        assert len(report.primary_cost_drivers) > 0

    def test_multi_cloud_provider_comparison(self) -> None:
        nodes = [
            DesignNode(
                id="app-1",
                slug="fastapi",
                category="compute",
                layer="application",
                replicas=2,
                protocols=["http"],
                limits={},
                config={},
            ),
            DesignNode(
                id="db-1",
                slug="postgresql",
                category="database",
                layer="data",
                replicas=2,
                protocols=["sql"],
                limits={},
                config={},
            ),
        ]

        report = calculate_cost_report(nodes, WorkloadInput(registered_users=100_000))
        comparisons = report.provider_comparison

        assert "aws" in comparisons
        assert "gcp" in comparisons
        assert "azure" in comparisons
        assert "self_hosted" in comparisons

        # Self-hosted amortized rates should be significantly less than cloud
        assert (
            comparisons["self_hosted"].monthly_total_usd
            < comparisons["aws"].monthly_total_usd
        )

    def test_finops_recommendations_triggered(self) -> None:
        # Architecture without cache or CDN under high traffic
        nodes = [
            DesignNode(
                id="app-1",
                slug="fastapi",
                category="compute",
                layer="application",
                replicas=6,
                protocols=["http"],
                limits={},
                config={},
            ),
            DesignNode(
                id="db-1",
                slug="postgresql",
                category="database",
                layer="data",
                replicas=2,
                protocols=["sql"],
                limits={},
                config={},
            ),
        ]

        workload = WorkloadInput(registered_users=500_000)
        report = calculate_cost_report(nodes, workload)

        # Should recommend adding cache, adding CDN, or ARM64 instances
        rec_text = " ".join(report.finops_recommendations)
        assert (
            "cache" in rec_text.lower()
            or "cdn" in rec_text.lower()
            or "graviton" in rec_text.lower()
        )
