"""Structured Component Registry schemas and hardware sizing constraints.

Defines operational bounds, capabilities, hardware limits, deployment options,
and sizing recommendations for the Architecture Intelligence Core.
Prevents the LLM from hallucinating instance sizes or impossible configurations.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.architecture_ir import ArchitectureLayer, ProtocolType


class ComponentCapability(StrEnum):
    """Specific architectural capability provided by a component."""

    IN_MEMORY_STORAGE = "in_memory_storage"
    PERSISTENT_STORAGE = "persistent_storage"
    ACID_TRANSACTIONS = "acid_transactions"
    KEY_VALUE = "key_value"
    DOCUMENT_STORE = "document_store"
    GRAPH_STORE = "graph_store"
    VECTOR_SEARCH = "vector_search"
    FULL_TEXT_SEARCH = "full_text_search"
    PUB_SUB = "pub_sub"
    STREAM_PROCESSING = "stream_processing"
    MESSAGE_QUEUE = "message_queue"
    L4_LOAD_BALANCING = "l4_load_balancing"
    L7_REVERSE_PROXY = "l7_reverse_proxy"
    API_ROUTING = "api_routing"
    TLS_TERMINATION = "tls_termination"
    RATE_LIMITING = "rate_limiting"
    EDGE_CACHING = "edge_caching"
    JWT_VALIDATION = "jwt_validation"
    BACKGROUND_JOB_EXECUTION = "background_job_execution"
    SCHEDULED_CRON = "scheduled_cron"
    METRICS_COLLECTION = "metrics_collection"
    DISTRIBUTED_TRACING = "distributed_tracing"


class DeploymentOption(StrEnum):
    """Available infrastructure deployment models."""

    SELF_HOSTED = "self_hosted"
    MANAGED_CLOUD = "managed_cloud"
    SERVERLESS = "serverless"
    CONTAINER = "container"


class HardwareSizingBounds(BaseModel):
    """Hardware footprint boundaries and capacity limits per node."""

    model_config = ConfigDict(extra="ignore")

    min_vcpu: float = Field(default=0.5, ge=0.1, description="Minimum operational vCPU")
    recommended_vcpu: float = Field(
        default=2.0, ge=0.5, description="Recommended baseline vCPU"
    )
    max_vcpu: float = Field(
        default=64.0, ge=1.0, description="Maximum single-node vCPU scale"
    )

    min_ram_gb: float = Field(
        default=1.0, ge=0.25, description="Minimum RAM in Gigabytes"
    )
    recommended_ram_gb: float = Field(
        default=4.0, ge=0.5, description="Recommended baseline RAM in Gigabytes"
    )
    max_ram_gb: float = Field(
        default=256.0, ge=1.0, description="Maximum single-node RAM scale in GB"
    )

    min_storage_gb: float = Field(
        default=0.0, ge=0.0, description="Minimum persistent disk required in GB"
    )
    recommended_storage_gb: float = Field(
        default=20.0, ge=0.0, description="Recommended baseline disk in GB"
    )

    max_connections: int = Field(
        default=1000, ge=10, description="Maximum concurrent connection limit"
    )
    throughput_qps_per_core: float = Field(
        default=500.0,
        ge=1.0,
        description="Estimated throughput capacity per provisioned vCPU core",
    )
    latency_baseline_ms: float = Field(
        default=5.0, ge=0.1, description="Expected internal latency in ms"
    )


class OperationalConstraints(BaseModel):
    """Architectural and infrastructure placement constraints."""

    model_config = ConfigDict(extra="ignore")

    requires_network: bool = Field(
        default=True, description="Must have valid network connectivity"
    )
    requires_persistent_storage: bool = Field(
        default=False, description="Requires non-volatile persistent disk"
    )
    supports_clustering: bool = Field(
        default=True, description="Supports multi-node cluster topology"
    )
    supports_read_replicas: bool = Field(
        default=True, description="Supports secondary read replicas"
    )
    supports_multi_region: bool = Field(
        default=False, description="Supports native active-active multi-region"
    )
    supports_automatic_failover: bool = Field(
        default=True, description="Supports automated primary election or failover"
    )
    max_network_bandwidth_gbps: float | None = Field(
        default=10.0, ge=0.1, description="Maximum network interface throughput"
    )


class ComponentDefinition(BaseModel):
    """Complete, verified catalog definition for an architectural technology."""

    model_config = ConfigDict(extra="ignore")

    slug: str = Field(..., min_length=2, max_length=100, description="Unique slug")
    name: str = Field(..., min_length=2, max_length=255, description="Display name")
    category: str = Field(..., description="Category (database, cache, compute, etc.)")
    layer: ArchitectureLayer = Field(..., description="Architectural tier")
    description: str = Field(..., description="Technical overview and primary role")

    protocols: list[ProtocolType] = Field(
        default_factory=list, description="Supported communication protocols"
    )
    capabilities: list[ComponentCapability] = Field(
        default_factory=list, description="List of verified capabilities"
    )
    deployment_options: list[DeploymentOption] = Field(
        default_factory=lambda: [
            DeploymentOption.SELF_HOSTED,
            DeploymentOption.MANAGED_CLOUD,
        ],
        description="Permitted deployment options",
    )

    sizing: HardwareSizingBounds = Field(default_factory=HardwareSizingBounds)
    constraints: OperationalConstraints = Field(default_factory=OperationalConstraints)

    failure_modes: list[dict[str, Any]] = Field(default_factory=list)
    cost_units: dict[str, Any] = Field(default_factory=dict)
    alternatives: list[str] = Field(default_factory=list)
    documentation_sources: list[str] = Field(
        default_factory=list,
        description="Authoritative reference IDs in knowledge base",
    )

    is_active: bool = Field(default=True)

    def calculate_recommended_sizing(
        self, target_qps: float, concurrent_users: int = 100
    ) -> dict[str, Any]:
        """Calculates deterministic hardware allocation based on target workload."""
        # vCPU requirement based on throughput capacity per core
        qps_per_core = max(self.sizing.throughput_qps_per_core, 1.0)
        needed_cores = max(target_qps / qps_per_core, self.sizing.min_vcpu)
        recommended_cores = min(
            max(needed_cores, self.sizing.recommended_vcpu), self.sizing.max_vcpu
        )

        # Connection capacity
        needed_connections = max(concurrent_users, 10)
        connection_headroom = needed_connections * 1.5

        # RAM requirement
        ram_gb = max(recommended_cores * 2.0, self.sizing.recommended_ram_gb)
        ram_gb = min(ram_gb, self.sizing.max_ram_gb)

        return {
            "vcpu": round(recommended_cores, 1),
            "ram_gb": round(ram_gb, 1),
            "storage_gb": self.sizing.recommended_storage_gb,
            "max_connections": int(
                min(connection_headroom, self.sizing.max_connections)
            ),
            "estimated_max_qps": round(recommended_cores * qps_per_core, 1),
        }
