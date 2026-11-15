"""Tests for Component Registry sizing, capabilities, and repository persistence.

Verifies:
1. Hardware sizing calculation based on target workload (QPS, concurrent users).
2. Capability and constraint validation on component definitions.
3. DesignRepository persistence and round-trip retrieval of canonical ArchitectureIR.
"""

import uuid

import pytest
from pydantic import ValidationError

from app.repositories.design_repository import DesignRepository
from app.schemas.architecture_ir import ArchitectureLayer, ProtocolType
from app.schemas.component_registry import (
    ComponentCapability,
    ComponentDefinition,
    DeploymentOption,
    HardwareSizingBounds,
    OperationalConstraints,
)
from app.schemas.planner import DesignSnapshot
from app.schemas.validator import DesignNode, DesignRequirements
from tests.test_architecture_ir import sample_architecture_ir


def sample_redis_definition() -> ComponentDefinition:
    """Builds a verified Redis definition with realistic sizing bounds."""
    return ComponentDefinition(
        slug="redis-cache",
        name="Redis In-Memory Data Store",
        category="cache",
        layer=ArchitectureLayer.DATA,
        description="In-memory key-value cache and data structure store.",
        protocols=[ProtocolType.RESP, ProtocolType.TCP],
        capabilities=[
            ComponentCapability.IN_MEMORY_STORAGE,
            ComponentCapability.KEY_VALUE,
            ComponentCapability.PUB_SUB,
        ],
        deployment_options=[
            DeploymentOption.SELF_HOSTED,
            DeploymentOption.MANAGED_CLOUD,
        ],
        sizing=HardwareSizingBounds(
            min_vcpu=1.0,
            recommended_vcpu=2.0,
            max_vcpu=32.0,
            min_ram_gb=1.0,
            recommended_ram_gb=8.0,
            max_ram_gb=128.0,
            max_connections=10000,
            throughput_qps_per_core=25000.0,
            latency_baseline_ms=0.5,
        ),
        constraints=OperationalConstraints(
            requires_network=True,
            requires_persistent_storage=False,
            supports_clustering=True,
            supports_read_replicas=True,
            supports_automatic_failover=True,
        ),
        alternatives=["memcached", "dragonfly"],
        documentation_sources=["redis_official_docs"],
    )


class TestComponentRegistry:
    """Tests ComponentDefinition constraints, capabilities, and sizing math."""

    def test_valid_component_definition(self) -> None:
        comp = sample_redis_definition()
        assert comp.slug == "redis-cache"
        assert comp.layer == ArchitectureLayer.DATA
        assert ComponentCapability.IN_MEMORY_STORAGE in comp.capabilities
        assert comp.sizing.throughput_qps_per_core == 25000.0

    def test_recommended_sizing_low_workload(self) -> None:
        comp = sample_redis_definition()
        # 1,000 QPS with 200 concurrent users
        sizing = comp.calculate_recommended_sizing(
            target_qps=1000.0, concurrent_users=200
        )

        # Minimum baseline holds: recommended_vcpu is 2.0, recommended_ram is 8.0
        assert sizing["vcpu"] == 2.0
        assert sizing["ram_gb"] == 8.0
        assert sizing["max_connections"] >= 300
        assert sizing["estimated_max_qps"] >= 50000.0

    def test_recommended_sizing_high_workload(self) -> None:
        comp = sample_redis_definition()
        # 200,000 QPS with 5,000 concurrent users
        sizing = comp.calculate_recommended_sizing(
            target_qps=200000.0, concurrent_users=5000
        )

        # 200,000 / 25,000 QPS per core = 8.0 vCPU
        assert sizing["vcpu"] == 8.0
        assert sizing["ram_gb"] == 16.0  # 8 cores * 2.0 GB = 16 GB
        assert sizing["max_connections"] == 7500  # 5,000 * 1.5
        assert sizing["estimated_max_qps"] == 200000.0

    def test_invalid_sizing_bounds(self) -> None:
        with pytest.raises(ValidationError):
            HardwareSizingBounds(min_vcpu=0.0)  # ge=0.1

        with pytest.raises(ValidationError):
            HardwareSizingBounds(min_ram_gb=0.1)  # ge=0.25


@pytest.mark.asyncio
async def test_design_repository_architecture_ir_persistence(test_db) -> None:
    """Verifies storing and retrieving canonical ArchitectureIR via DesignRepository."""
    repo = DesignRepository(test_db)
    project_id = uuid.uuid4()

    # Generate a canonical ArchitectureIR
    canonical_ir = sample_architecture_ir()
    ir_dict = canonical_ir.model_dump(mode="json")

    snapshot = DesignSnapshot(
        title="Architecture IR Persistence Test",
        summary="Testing ArchitectureIR persistence in normalized repository.",
        requirements=DesignRequirements(expected_qps=500),
        nodes=[
            DesignNode(
                id="c-cache",
                slug="redis-cache",
                category="cache",
                layer="data",
                replicas=2,
            )
        ],
        edges=[],
        architecture_ir=ir_dict,
    )

    # Persist via repository
    design = await repo.create(
        project_id=project_id,
        snapshot=snapshot,
        parent_version=None,
        creator="planner",
    )
    await test_db.flush()

    assert design.version == 1
    assert design.architecture_ir is not None
    assert (
        design.architecture_ir["title"] == "Tinder-like Scalable Matching Architecture"
    )

    # Test helper method get_architecture_ir()
    parsed_ir = design.get_architecture_ir()
    assert parsed_ir is not None
    assert parsed_ir.title == "Tinder-like Scalable Matching Architecture"
    assert len(parsed_ir.components) == 5

    # Retrieve from repository via to_response()
    response = repo.to_response(design)
    assert response.architecture_ir is not None
    assert response.architecture_ir["schema_version"] == "2.0.0"
