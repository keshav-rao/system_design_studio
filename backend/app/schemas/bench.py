"""Schemas for SDS-Bench 100 Quality Assurance & Evaluation Framework."""

from pydantic import BaseModel, ConfigDict, Field


class BenchmarkRequirements(BaseModel):
    """Target non-functional requirements for a benchmark case."""

    model_config = ConfigDict(extra="forbid")

    expected_users: int = Field(default=100_000, ge=1)
    expected_qps: int = Field(default=1_000, ge=1)
    availability_target: float = Field(default=99.9, ge=90.0, le=99.999)
    data_durability_required: bool = True
    regions: int = Field(default=1, ge=1, le=10)
    strict_consistency_required: bool = False


class BenchmarkTestCase(BaseModel):
    """Specification of a system design benchmark scenario."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    category: str
    description: str
    requirements: BenchmarkRequirements
    expected_components: list[str] = Field(
        default_factory=list,
        description="List of component categories or slugs expected in a sound design.",
    )
    prohibited_anti_patterns: list[str] = Field(
        default_factory=list,
        description="Specific architectural anti-patterns that must not be present.",
    )
    grounding_tags: list[str] = Field(
        default_factory=list,
        description="Domain keywords for grounding verification.",
    )


class BenchmarkCaseResult(BaseModel):
    """Evaluation result for an individual benchmark run."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    name: str
    category: str
    success: bool
    schema_valid: bool
    deterministic_valid: bool
    rules_passed_count: int
    total_rules_count: int
    overengineering_detected: bool
    requirement_coverage_pct: float
    latency_ms: float
    validation_errors: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)


class SDSBenchReport(BaseModel):
    """Aggregated evaluation metrics for SDS-Bench 100."""

    model_config = ConfigDict(extra="forbid")

    total_cases: int
    passed_cases: int
    schema_validity_pct: float
    deterministic_pass_pct: float
    overengineering_rate_pct: float
    avg_requirement_coverage_pct: float
    total_duration_sec: float
    category_breakdown: dict[str, dict[str, float]] = Field(default_factory=dict)
    results: list[BenchmarkCaseResult] = Field(default_factory=list)
