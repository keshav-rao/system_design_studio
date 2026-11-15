"""Schemas for Mathematical Workload Capacity & Resource Sizing Model."""

from pydantic import BaseModel, ConfigDict, Field


class WorkloadInput(BaseModel):
    """Explicit workload parameters eliminating naive user-count assumptions."""

    model_config = ConfigDict(extra="forbid")

    registered_users: int = Field(
        default=100_000,
        ge=100,
        description="Total registered user accounts in the system.",
    )
    active_user_ratio: float = Field(
        default=0.15,
        ge=0.01,
        le=1.0,
        description="Daily Active Users ratio alpha_active (DAU / Registered).",
    )
    concurrency_ratio: float = Field(
        default=0.10,
        ge=0.01,
        le=1.0,
        description="Peak Concurrent Users ratio beta_concurrency (PCU / DAU).",
    )
    actions_per_minute: float = Field(
        default=12.0,
        ge=0.1,
        le=600.0,
        description=(
            "Average actions / requests triggered per concurrent user per minute."
        ),
    )
    read_ratio: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        description="Fraction of traffic that is read operations (r_read).",
    )
    cache_hit_rate: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Expected cache hit rate eta for read requests.",
    )
    avg_entity_size_kb: float = Field(
        default=4.0,
        ge=0.1,
        description="Average record / entity data size in kilobytes.",
    )
    avg_payload_size_kb: float = Field(
        default=8.0,
        ge=0.1,
        description="Average wire payload size in kilobytes for network transfer.",
    )


class WorkloadMetrics(BaseModel):
    """Calculated mathematical metrics derived from WorkloadInput."""

    model_config = ConfigDict(extra="forbid")

    dau: int = Field(description="Daily active users.")
    peak_concurrent_users: int = Field(
        description="Peak concurrent active users (PCU)."
    )
    peak_rps: float = Field(
        description="Total peak requests per second across all tiers."
    )
    read_rps: float = Field(description="Peak read requests per second.")
    write_rps: float = Field(description="Peak write requests per second.")
    db_read_rps: float = Field(
        description="Database read throughput after cache offload."
    )
    db_write_rps: float = Field(description="Database write throughput.")
    working_set_memory_gb: float = Field(
        description="Estimated working set RAM (with 25% headroom) in GB."
    )
    monthly_egress_gb: float = Field(
        description="Estimated monthly network egress in GB."
    )
    monthly_requests: int = Field(
        description="Estimated monthly total HTTP/API requests."
    )


class ComponentCapacitySpec(BaseModel):
    """Resource allocation and capacity metrics for an architecture component."""

    model_config = ConfigDict(extra="forbid")

    component_id: str
    slug: str
    category: str
    recommended_replicas: int = Field(ge=1)
    recommended_vcpu: float = Field(ge=0.5)
    recommended_ram_gb: float = Field(ge=0.5)
    max_supported_qps: float = Field(ge=1.0)
    headroom_pct: float = Field(
        description="Safety headroom percentage above peak demand."
    )


class ArchitectureCapacityReport(BaseModel):
    """Aggregated capacity analysis for an entire architecture."""

    model_config = ConfigDict(extra="forbid")

    workload: WorkloadInput
    metrics: WorkloadMetrics
    components: list[ComponentCapacitySpec]
    total_recommended_vcpu: float
    total_recommended_ram_gb: float
    bottleneck_component_id: str | None = None
    system_headroom_pct: float
