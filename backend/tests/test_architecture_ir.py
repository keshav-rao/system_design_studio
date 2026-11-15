"""Tests for Canonical Architecture Intermediate Representation (Architecture IR v2.0).

Verifies schema validity, Pydantic constraints, boundary hierarchy,
lookup utilities, JSON serialization round-trip, and bridge conversion
to DesignDocument for ValidatorService.
"""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.architecture_ir import (
    ArchitectureIR,
    ArchitectureLayer,
    BoundaryType,
    CommunicationPattern,
    ComponentResourceSpec,
    ComponentScaling,
    IRBoundary,
    IRComponent,
    IRConnection,
    ProtocolType,
)
from app.schemas.validator import DesignRequirements
from app.services.validator.validator_service import ValidatorService


def sample_architecture_ir() -> ArchitectureIR:
    """Builds a realistic Tinder-like matching architecture using Architecture IR."""
    project_id = uuid.uuid4()
    arch_id = uuid.uuid4()

    # Boundaries
    vpc_boundary = IRBoundary(
        id="bnd-vpc-prod",
        name="AWS Production VPC (us-east-1)",
        type=BoundaryType.VPC,
        metadata={"cidr": "10.0.0.0/16"},
    )
    dmz_subnet = IRBoundary(
        id="bnd-sub-dmz",
        name="Public Ingress Subnet",
        type=BoundaryType.PUBLIC_SUBNET,
        parent_boundary_id="bnd-vpc-prod",
    )
    priv_subnet = IRBoundary(
        id="bnd-sub-priv",
        name="Private App Subnet",
        type=BoundaryType.PRIVATE_SUBNET,
        parent_boundary_id="bnd-vpc-prod",
    )
    data_subnet = IRBoundary(
        id="bnd-sub-data",
        name="Isolated Data Subnet",
        type=BoundaryType.PRIVATE_SUBNET,
        parent_boundary_id="bnd-vpc-prod",
    )

    # Components
    cdn = IRComponent(
        id="comp-cdn-01",
        catalog_slug="cloudflare-cdn",
        category="cdn",
        name="Cloudflare Edge CDN",
        layer=ArchitectureLayer.EDGE,
        purpose="Cache static media assets and terminate TLS at edge",
        scaling=ComponentScaling(current_replicas=1),
        resources=ComponentResourceSpec(vcpu=1.0, ram_gb=1.0, bandwidth_mbps=1000.0),
    )
    gateway = IRComponent(
        id="comp-gw-01",
        catalog_slug="kong-api-gateway",
        category="gateway",
        name="Kong API Gateway",
        layer=ArchitectureLayer.GATEWAY,
        purpose="Route traffic, rate-limit clients, and validate JWT tokens",
        boundary_id="bnd-sub-dmz",
        scaling=ComponentScaling(min_replicas=2, max_replicas=6, current_replicas=2),
        resources=ComponentResourceSpec(vcpu=2.0, ram_gb=4.0),
        requirement_ids=["REQ-SEC-01", "REQ-SCALE-01"],
    )
    app = IRComponent(
        id="comp-app-01",
        catalog_slug="fastapi-app-server",
        category="compute",
        name="FastAPI Core Matching Service",
        layer=ArchitectureLayer.COMPUTE,
        purpose="Execute candidate scoring and match lifecycle",
        boundary_id="bnd-sub-priv",
        scaling=ComponentScaling(min_replicas=4, max_replicas=16, current_replicas=4),
        resources=ComponentResourceSpec(vcpu=4.0, ram_gb=8.0),
        requirement_ids=["REQ-PERF-01"],
        evidence_ids=["EVD-001"],
    )
    cache = IRComponent(
        id="comp-cache-01",
        catalog_slug="redis-cache",
        category="cache",
        name="Redis Profile Cache",
        layer=ArchitectureLayer.DATA,
        purpose="Sub-millisecond read cache for active user cards",
        boundary_id="bnd-sub-data",
        scaling=ComponentScaling(current_replicas=2),
        resources=ComponentResourceSpec(vcpu=2.0, ram_gb=16.0),
        configuration={"eviction_policy": "allkeys-lru"},
    )
    db = IRComponent(
        id="comp-db-01",
        catalog_slug="postgresql",
        category="database",
        name="PostgreSQL Primary Cluster",
        layer=ArchitectureLayer.DATA,
        purpose="ACID persistent records for user profiles and matches",
        boundary_id="bnd-sub-data",
        scaling=ComponentScaling(current_replicas=2),
        resources=ComponentResourceSpec(
            vcpu=8.0, ram_gb=32.0, storage_gb=500.0, iops=3000
        ),
        decision_id="ADR-002",
    )

    # Connections
    conn_cdn_gw = IRConnection(
        id="conn-01",
        source_id="comp-cdn-01",
        target_id="comp-gw-01",
        protocol=ProtocolType.HTTP_REST,
        pattern=CommunicationPattern.SYNCHRONOUS_REQ_RES,
        payload_description="User HTTP Ingress Requests",
        timeout_ms=3000,
    )
    conn_gw_app = IRConnection(
        id="conn-02",
        source_id="comp-gw-01",
        target_id="comp-app-01",
        protocol=ProtocolType.HTTP_REST,
        pattern=CommunicationPattern.SYNCHRONOUS_REQ_RES,
        payload_description="Authenticated Proxy Requests",
        timeout_ms=5000,
    )
    conn_app_cache = IRConnection(
        id="conn-03",
        source_id="comp-app-01",
        target_id="comp-cache-01",
        protocol=ProtocolType.RESP,
        pattern=CommunicationPattern.CACHE_ASIDE,
        payload_description="Cached Candidate Profile IDs",
        timeout_ms=50,
    )
    conn_app_db = IRConnection(
        id="conn-04",
        source_id="comp-app-01",
        target_id="comp-db-01",
        protocol=ProtocolType.SQL,
        pattern=CommunicationPattern.SYNCHRONOUS_REQ_RES,
        payload_description="Transactional Write and Profile Mutations",
        timeout_ms=1000,
    )

    return ArchitectureIR(
        project_id=project_id,
        architecture_id=arch_id,
        version=1,
        title="Tinder-like Scalable Matching Architecture",
        summary="High-throughput location matching and swipe processing engine.",
        boundaries=[vpc_boundary, dmz_subnet, priv_subnet, data_subnet],
        components=[cdn, gateway, app, cache, db],
        connections=[conn_cdn_gw, conn_gw_app, conn_app_cache, conn_app_db],
        requirements=DesignRequirements(
            expected_users=20000,
            expected_qps=1500,
            availability_target=99.95,
            data_durability_required=True,
            regions=1,
        ),
        layout_metadata={
            "comp-cdn-01": {"x": 300.0, "y": 50.0},
            "comp-gw-01": {"x": 300.0, "y": 180.0},
            "comp-app-01": {"x": 300.0, "y": 320.0},
            "comp-cache-01": {"x": 150.0, "y": 480.0},
            "comp-db-01": {"x": 450.0, "y": 480.0},
        },
    )


class TestArchitectureIR:
    """Suite testing canonical graph creation, validation, and utilities."""

    def test_valid_instantiation(self) -> None:
        arch = sample_architecture_ir()
        assert arch.schema_version == "2.0.0"
        assert arch.version == 1
        assert len(arch.components) == 5
        assert len(arch.connections) == 4
        assert len(arch.boundaries) == 4
        assert arch.requirements.expected_qps == 1500

    def test_lookup_utilities(self) -> None:
        arch = sample_architecture_ir()

        # Lookup component
        comp = arch.get_component("comp-app-01")
        assert comp is not None
        assert comp.name == "FastAPI Core Matching Service"
        assert comp.layer == ArchitectureLayer.COMPUTE
        assert comp.resources.vcpu == 4.0

        # Nonexistent component
        assert arch.get_component("comp-nonexistent") is None

        # Incoming / Outgoing connections
        incoming = arch.get_incoming_connections("comp-app-01")
        assert len(incoming) == 1
        assert incoming[0].source_id == "comp-gw-01"

        outgoing = arch.get_outgoing_connections("comp-app-01")
        assert len(outgoing) == 2
        target_ids = {c.target_id for c in outgoing}
        assert target_ids == {"comp-cache-01", "comp-db-01"}

        # Lookup boundary
        bnd = arch.get_boundary("bnd-sub-data")
        assert bnd is not None
        assert bnd.parent_boundary_id == "bnd-vpc-prod"

    def test_pydantic_schema_validation_failures(self) -> None:
        """Ensures bad or out-of-range values raise ValidationError."""
        # 1. Invalid layer string
        with pytest.raises(ValidationError):
            IRComponent(
                id="c1",
                catalog_slug="redis",
                category="cache",
                name="Bad Layer",
                layer="invalid_tier",  # type: ignore[arg-type]
                purpose="Testing validation",
            )

        # 2. Negative replica count
        with pytest.raises(ValidationError):
            ComponentScaling(min_replicas=0)

        # 3. Target CPU out of bounds (10-90)
        with pytest.raises(ValidationError):
            ComponentScaling(target_cpu_utilization=95.0)

        # 4. Zero components in ArchitectureIR (min_length=1)
        with pytest.raises(ValidationError):
            ArchitectureIR(
                project_id=uuid.uuid4(),
                title="Empty",
                summary="Empty architecture",
                components=[],
            )

    def test_json_round_trip(self) -> None:
        """Verifies dump and load preserve all properties and metadata."""
        arch = sample_architecture_ir()
        json_str = arch.model_dump_json()

        loaded = ArchitectureIR.model_validate_json(json_str)
        assert loaded.project_id == arch.project_id
        assert loaded.architecture_id == arch.architecture_id
        assert len(loaded.components) == len(arch.components)
        assert loaded.layout_metadata["comp-cdn-01"]["x"] == 300.0

    def test_as_design_document_bridge_with_validator_service(self) -> None:
        """Ensures ArchitectureIR cleanly converts to DesignDocument and validates."""
        arch = sample_architecture_ir()
        design_doc = arch.as_design_document()

        assert len(design_doc.nodes) == len(arch.components)
        assert len(design_doc.edges) == len(arch.connections)
        assert design_doc.requirements.expected_qps == 1500

        # Execute existing ValidatorService rules over the bridge document
        validator = ValidatorService()
        result = validator.validate(design_doc)

        assert result.valid is True
        assert result.errors == 0
        assert len(result.rules_executed) >= 10
