"""Schemas for Multi-Cloud Resource-Based Pricing Engine."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.capacity import WorkloadMetrics


class CloudProvider(StrEnum):
    """Supported cloud infrastructure providers."""

    AWS = "aws"
    GCP = "gcp"
    AZURE = "azure"
    SELF_HOSTED = "self_hosted"


class ComponentCostItem(BaseModel):
    """Granular monthly cost breakdown for an individual component."""

    model_config = ConfigDict(extra="forbid")

    component_id: str
    slug: str
    category: str
    replicas: int = Field(ge=1)
    vcpu_per_replica: float = Field(ge=0.5)
    ram_gb_per_replica: float = Field(ge=0.5)
    monthly_compute_usd: float = Field(ge=0.0)
    monthly_storage_usd: float = Field(ge=0.0)
    monthly_total_usd: float = Field(ge=0.0)


class ProviderCostComparison(BaseModel):
    """Monthly cost totals across different infrastructure providers."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    monthly_total_usd: float
    compute_usd: float
    database_usd: float
    cache_usd: float
    storage_usd: float
    egress_usd: float
    primary_cost_driver: str


class ArchitectureCostReport(BaseModel):
    """Complete transparent multi-cloud FinOps report for an architecture."""

    model_config = ConfigDict(extra="forbid")

    currency: str = "USD"
    selected_provider: str
    workload_metrics: WorkloadMetrics
    monthly_total_usd: float
    compute_total_usd: float
    database_total_usd: float
    cache_total_usd: float
    storage_total_usd: float
    egress_total_usd: float
    serverless_monthly_total_usd: float
    items: list[ComponentCostItem]
    provider_comparison: dict[str, ProviderCostComparison]
    primary_cost_drivers: list[str]
    finops_recommendations: list[str]
