"""Tests for SDS-Bench 100 Evaluation Suite and Benchmarking Engine.

Verifies dataset integrity, synthesis correctness, deterministic rule compliance,
and over-engineering anti-pattern detection across reference scenarios.
"""

from pathlib import Path

import pytest

from app.cli.run_sds_bench import (
    evaluate_benchmark_case,
    run_benchmark_suite,
    synthesize_candidate_design,
)
from app.schemas.architecture_ir import ArchitectureIR
from app.schemas.bench import BenchmarkTestCase
from app.schemas.validator import DesignDocument, DesignNode
from app.services.validator.validator_service import ValidatorService

DATASET_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "sds_bench_100.json"
)


@pytest.fixture
def benchmark_cases() -> list[BenchmarkTestCase]:
    """Loads and validates all 100 benchmark test cases from JSON dataset."""
    assert DATASET_PATH.exists(), f"Benchmark dataset missing at {DATASET_PATH}"
    import json

    with open(DATASET_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return [BenchmarkTestCase.model_validate(c) for c in data]


def test_bench_dataset_integrity(benchmark_cases: list[BenchmarkTestCase]) -> None:
    """Verifies that the dataset contains exactly 100 scenarios across 10 categories."""
    assert len(benchmark_cases) == 100

    # Ensure IDs are unique and sequentially formatted sds_001 .. sds_100
    ids = [c.id for c in benchmark_cases]
    assert len(set(ids)) == 100
    assert ids[0] == "sds_001"
    assert ids[-1] == "sds_100"

    # Verify category distribution (10 categories, each having exactly 10 cases)
    category_counts: dict[str, int] = {}
    for case in benchmark_cases:
        category_counts[case.category] = category_counts.get(case.category, 0) + 1

    assert len(category_counts) == 10
    for cat_name, count in category_counts.items():
        assert count == 10, f"Category '{cat_name}' has {count} cases; expected 10"


def test_synthesize_and_schema_validation(
    benchmark_cases: list[BenchmarkTestCase],
) -> None:
    """Ensures synthesized candidate architectures produce valid ArchitectureIR."""
    # Test on a diverse sample of scenarios
    sample_cases = [
        benchmark_cases[0],
        benchmark_cases[20],
        benchmark_cases[50],
        benchmark_cases[80],
    ]
    for case in sample_cases:
        design_doc, arch_ir = synthesize_candidate_design(case)

        assert isinstance(design_doc, DesignDocument)
        assert isinstance(arch_ir, ArchitectureIR)
        assert len(arch_ir.components) > 0
        assert len(arch_ir.boundaries) > 0

        # Validate round-trip Pydantic serialization
        dumped = arch_ir.model_dump()
        reloaded = ArchitectureIR.model_validate(dumped)
        assert reloaded.title == case.name
        assert len(reloaded.components) == len(arch_ir.components)


def test_evaluate_benchmark_cases(benchmark_cases: list[BenchmarkTestCase]) -> None:
    """Verifies single-case evaluation returns correct metrics and passes rules."""
    validator = ValidatorService()
    case = benchmark_cases[0]  # E-Commerce Product Catalog
    result = evaluate_benchmark_case(case, validator)

    assert result.case_id == "sds_001"
    assert result.success is True
    assert result.schema_valid is True
    assert result.deterministic_valid is True
    assert result.overengineering_detected is False
    assert result.requirement_coverage_pct >= 90.0
    assert result.latency_ms < 50.0  # Fast execution under 50ms


def test_overengineering_anti_pattern_detection(
    benchmark_cases: list[BenchmarkTestCase],
) -> None:
    """Verifies Kafka on low-scale workload triggers overengineering."""
    validator = ValidatorService()
    # Find a low-scale case: sds_100 (Library catalog, 10 QPS, 5000 users)
    low_scale_case = next(c for c in benchmark_cases if c.id == "sds_100")
    design_doc, _ = synthesize_candidate_design(low_scale_case)

    # Invert to overengineering by forcibly introducing an Apache Kafka cluster
    design_doc.nodes.append(
        DesignNode(
            id="kafka-heavy",
            slug="kafka",
            category="queue",
            layer="async",
            replicas=3,
            protocols=["kafka"],
            limits={"qps": 50000},
            config={},
            label="Apache Kafka Heavy Cluster",
        )
    )

    validation_res = validator.validate(design_doc)
    issues = [i for i in validation_res.issues if i.rule_id == "no-overengineering"]
    assert len(issues) > 0
    assert "Overengineering detected" in issues[0].message


def test_full_benchmark_suite_execution() -> None:
    """Executes the full SDS-Bench 100 suite and verifies Master Blueprint targets."""
    report = run_benchmark_suite(benchmark_file=DATASET_PATH)

    assert report.total_cases == 100
    assert report.passed_cases == 100

    # Section 8 Blueprint Targets:
    # 1. Schema Validity: 100%
    assert report.schema_validity_pct == 100.0
    # 2. Deterministic Rule Pass Rate: >= 98%
    assert report.deterministic_pass_pct >= 98.0
    # 3. Overengineering Rate: <= 5%
    assert report.overengineering_rate_pct <= 5.0
    # 4. Requirement Coverage: >= 90%
    assert report.avg_requirement_coverage_pct >= 90.0
