"""Canonical Architecture Intermediate Representation (Architecture IR v2.0).

Decouples technical semantics, infrastructure placement, protocols,
and decision grounding from frontend visual layout coordinates.
Serves as the single source of truth for canvas rendering, validation,
multi-perspective view projection, capacity modeling, and cost estimation.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.validator import (
    DesignDocument,
    DesignEdge,
    DesignNode,
    DesignRequirements,
)


class ArchitectureLayer(StrEnum):
    """Architectural layer/tier of an infrastructure or application component."""

    CLIENT = "client"
    EDGE = "edge"
    GATEWAY = "gateway"
    APPLICATION = "application"
    COMPUTE = "compute"
    DATA = "data"
    ASYNC = "async"
    STORAGE = "storage"
    INFRA = "infra"
    SECURITY = "security"
    OBSERVABILITY = "observability"


class ProtocolType(StrEnum):
    """Network, application, and database communication protocols."""

    HTTP_REST = "HTTP/REST"
    GRPC = "gRPC"
    GRAPHQL = "GraphQL"
    WEBSOCKET = "WebSocket"
    SQL = "SQL"
    RESP = "RESP"  # Redis Serialization Protocol
    KAFKA_PROTOCOL = "Kafka"
    AMQP = "AMQP"
    S3_API = "S3 API"
    DNS = "DNS"
    TCP = "TCP"


class CommunicationPattern(StrEnum):
    """Interaction topology pattern between components."""

    SYNCHRONOUS_REQ_RES = "sync_request_response"
    ASYNCHRONOUS_EVENT = "async_event_publish"
    STREAMING = "streaming"
    CACHE_ASIDE = "cache_aside"
    WRITE_THROUGH = "write_through"
    BATCH = "batch"


class BoundaryType(StrEnum):
    """Logical, physical, and network isolation boundaries."""

    SYSTEM_CONTEXT = "system_context"
    CLOUD_REGION = "cloud_region"
    AVAILABILITY_ZONE = "availability_zone"
    VPC = "vpc"
    PRIVATE_SUBNET = "private_subnet"
    PUBLIC_SUBNET = "public_subnet"
    K8S_NAMESPACE = "k8s_namespace"
    SECURITY_ENCLAVE = "security_enclave"


class RequirementPriority(StrEnum):
    """Relative importance of a functional requirement."""

    MUST = "must"
    SHOULD = "should"
    COULD = "could"


class FunctionalRequirement(BaseModel):
    """A user-visible capability the architecture must support."""

    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=2)
    description: str = Field(..., min_length=3)
    priority: RequirementPriority = RequirementPriority.MUST


class DomainEntity(BaseModel):
    """A domain concept and its key data relationships."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=2)
    description: str = Field(..., min_length=3)
    attributes: list[str] = Field(default_factory=list)
    relationships: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Sizing and Resource Allocation
# ---------------------------------------------------------------------------


class ComponentScaling(BaseModel):
    """Horizontal and auto-scaling configuration."""

    model_config = ConfigDict(extra="ignore")

    min_replicas: int = Field(default=1, ge=1, description="Minimum instance count")
    max_replicas: int = Field(default=1, ge=1, description="Maximum auto-scaled count")
    current_replicas: int = Field(default=1, ge=1, description="Active replica count")
    auto_scaling: bool = Field(
        default=False, description="Whether horizontal autoscaling is enabled"
    )
    target_cpu_utilization: float | None = Field(
        default=None, ge=10.0, le=90.0, description="HPA target CPU % threshold"
    )


class ComponentResourceSpec(BaseModel):
    """Quantitative hardware footprint for capacity and cost modeling."""

    model_config = ConfigDict(extra="ignore")

    vcpu: float = Field(default=1.0, ge=0.1, description="vCPU allocation per instance")
    ram_gb: float = Field(
        default=2.0, ge=0.1, description="RAM in Gigabytes per instance"
    )
    storage_gb: float = Field(
        default=10.0, ge=0.0, description="Persistent disk in GB per instance"
    )
    iops: int | None = Field(default=None, ge=0, description="Provisioned IOPS")
    bandwidth_mbps: float | None = Field(
        default=None, ge=0.0, description="Allocated network bandwidth in Mbps"
    )


# ---------------------------------------------------------------------------
# Core Entities: Component, Connection, Boundary
# ---------------------------------------------------------------------------


class IRComponent(BaseModel):
    """A semantic component in the architecture graph."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(
        ...,
        min_length=1,
        description="Unique immutable instance ID within design",
    )
    catalog_slug: str = Field(
        ...,
        min_length=1,
        description="Foreign key to component catalog (e.g. postgresql, redis, kong)",
    )
    category: str = Field(
        ...,
        min_length=1,
        description="Catalog category (e.g. database, cache, compute, gateway, cdn)",
    )
    name: str = Field(
        ...,
        min_length=1,
        description="Human-readable instance name (e.g. Profile Database)",
    )
    layer: ArchitectureLayer = Field(..., description="Architectural tier")
    purpose: str = Field(
        ...,
        min_length=3,
        description="Specific business and technical role in the system",
    )
    boundary_id: str | None = Field(
        default=None, description="ID of the boundary containing this component"
    )

    scaling: ComponentScaling = Field(default_factory=ComponentScaling)
    resources: ComponentResourceSpec = Field(default_factory=ComponentResourceSpec)
    operational_limits: dict[str, Any] = Field(
        default_factory=dict,
        description="Catalog-backed throughput, latency, and capacity limits",
    )
    configuration: dict[str, Any] = Field(
        default_factory=dict, description="Component-specific configuration parameters"
    )

    requirement_ids: list[str] = Field(
        default_factory=list, description="IDs of functional/NFR requirements addressed"
    )
    decision_id: str | None = Field(
        default=None,
        description="Foreign key to associated Architecture Decision Record (ADR)",
    )
    evidence_ids: list[str] = Field(
        default_factory=list,
        description="Grounding citation IDs from Qdrant knowledge base",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions made regarding sizing or behavior",
    )
    alternatives_considered: list[str] = Field(
        default_factory=list, description="Catalog slugs of rejected alternatives"
    )


class IRConnection(BaseModel):
    """A directed communication or data flow path between two components."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(
        ..., min_length=1, description="Unique connection ID (e.g. conn-gw-to-app)"
    )
    source_id: str = Field(..., min_length=1, description="Source IRComponent ID")
    target_id: str = Field(..., min_length=1, description="Target IRComponent ID")
    protocol: ProtocolType = Field(..., description="Communication protocol")
    pattern: CommunicationPattern = Field(
        default=CommunicationPattern.SYNCHRONOUS_REQ_RES,
        description="Interaction pattern",
    )
    data_classification: str = Field(
        default="internal",
        description="Data sensitivity: public, internal, confidential, pii",
    )
    payload_description: str = Field(
        ...,
        min_length=1,
        description="Nature of data exchanged (e.g. User Profile JSON)",
    )
    synchronous: bool = Field(
        default=True, description="Whether caller blocks waiting for response"
    )
    timeout_ms: int | None = Field(
        default=5000, ge=1, description="Call timeout in milliseconds"
    )
    retry_count: int | None = Field(
        default=3, ge=0, description="Automatic retry attempts on failure"
    )


class IRBoundary(BaseModel):
    """An isolation, deployment, or network boundary."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(
        ..., min_length=1, description="Unique boundary ID (e.g. bnd-vpc-prod)"
    )
    name: str = Field(
        ...,
        min_length=1,
        description="Human-readable boundary name (e.g. AWS us-east-1 VPC)",
    )
    type: BoundaryType = Field(..., description="Type of isolation boundary")
    parent_boundary_id: str | None = Field(
        default=None, description="Parent boundary ID for nested hierarchies"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Region code, CIDR block, or VPC ID"
    )


# ---------------------------------------------------------------------------
# Canonical Graph Root
# ---------------------------------------------------------------------------


class ArchitectureIR(BaseModel):
    """Canonical Architecture Intermediate Representation (Architecture IR v2.0).

    Source of truth for all diagram views, validation rules, capacity models,
    cost calculations, and export artifacts.
    """

    model_config = ConfigDict(extra="ignore")

    schema_version: str = Field(
        default="2.0.0", description="SemVer of canonical IR schema"
    )
    project_id: uuid.UUID = Field(..., description="Associated Project ID")
    architecture_id: uuid.UUID = Field(
        default_factory=uuid.uuid4, description="Unique Architecture ID"
    )
    version: int = Field(
        default=1, ge=1, description="Monotonically increasing version number"
    )
    parent_version: int | None = Field(
        default=None, description="Parent version if produced by patch/redesign"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="UTC creation timestamp",
    )

    title: str = Field(..., min_length=3, description="Architecture title")
    summary: str = Field(..., min_length=10, description="Comprehensive system summary")

    boundaries: list[IRBoundary] = Field(
        default_factory=list, description="Logical and physical boundaries"
    )
    components: list[IRComponent] = Field(
        ..., min_length=1, description="All components in the architecture"
    )
    connections: list[IRConnection] = Field(
        default_factory=list, description="All connections between components"
    )

    requirements: DesignRequirements = Field(
        default_factory=DesignRequirements,
        description="Non-functional requirements satisfied by this design",
    )
    functional_requirements: list[FunctionalRequirement] = Field(
        default_factory=list, description="Reviewed capabilities for this system"
    )
    domain_entities: list[DomainEntity] = Field(
        default_factory=list, description="Core domain model inferred for this system"
    )
    adrs: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Synthesized Architecture Decision Records (ADRs)",
    )

    # Decoupled visual canvas coordinates: { component_id: {"x": 100.0, "y": 200.0} }
    layout_metadata: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Visual position metadata decoupled from technical semantics",
    )

    # -----------------------------------------------------------------------
    # Query & Utility Methods
    # -----------------------------------------------------------------------

    def get_component(self, comp_id: str) -> IRComponent | None:
        """Lookup component by ID."""
        for c in self.components:
            if c.id == comp_id:
                return c
        return None

    def get_boundary(self, boundary_id: str) -> IRBoundary | None:
        """Lookup boundary by ID."""
        for b in self.boundaries:
            if b.id == boundary_id:
                return b
        return None

    def get_incoming_connections(self, comp_id: str) -> list[IRConnection]:
        """Return all connections terminating at comp_id."""
        return [conn for conn in self.connections if conn.target_id == comp_id]

    def get_outgoing_connections(self, comp_id: str) -> list[IRConnection]:
        """Return all connections originating at comp_id."""
        return [conn for conn in self.connections if conn.source_id == comp_id]

    def as_design_document(self) -> DesignDocument:
        """Bridge to existing DesignDocument for ValidatorService compatibility."""
        nodes: list[DesignNode] = []
        for comp in self.components:
            pos = self.layout_metadata.get(comp.id)
            node = DesignNode(
                id=comp.id,
                slug=comp.catalog_slug,
                category=comp.category,
                layer=comp.layer.value,
                replicas=comp.scaling.current_replicas,
                protocols=[
                    conn.protocol.value
                    for conn in self.connections
                    if conn.source_id == comp.id or conn.target_id == comp.id
                ],
                limits={
                    **comp.operational_limits,
                    "vcpu": comp.resources.vcpu,
                    "ram_gb": comp.resources.ram_gb,
                    "storage_gb": comp.resources.storage_gb,
                },
                config=comp.configuration,
                label=comp.name,
                rationale=comp.purpose,
                evidence_ids=comp.evidence_ids,
                assumptions=comp.assumptions,
                alternatives=comp.alternatives_considered,
                position=pos,
            )
            nodes.append(node)

        edges: list[DesignEdge] = [
            DesignEdge(
                source_id=conn.source_id,
                target_id=conn.target_id,
                protocol=conn.protocol.value,
                label=f"{conn.protocol.value}: {conn.payload_description}",
            )
            for conn in self.connections
        ]

        return DesignDocument(
            nodes=nodes,
            edges=edges,
            requirements=self.requirements,
        )
