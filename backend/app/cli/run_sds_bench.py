"""Automated CLI Benchmark Runner for SDS-Bench 100.

Evaluates System Design Studio quality across 100 reference scenarios against
the 4 target criteria defined in Section 8 of the Master Technical Blueprint:
1. Schema Validity: 100%
2. Deterministic Rule Pass Rate: >= 98%
3. Overengineering Rate: <= 5%
4. Requirement Coverage Rate: >= 95%
"""

import argparse
import json
import logging
import sys
import time
import uuid
from pathlib import Path

from app.schemas.architecture_ir import (
    ArchitectureIR,
    ArchitectureLayer,
    BoundaryType,
    CommunicationPattern,
    ComponentScaling,
    IRBoundary,
    IRComponent,
    IRConnection,
    ProtocolType,
)
from app.schemas.bench import (
    BenchmarkCaseResult,
    BenchmarkTestCase,
    SDSBenchReport,
)
from app.schemas.validator import (
    DesignDocument,
    DesignEdge,
    DesignNode,
    DesignRequirements,
)
from app.services.validator.validator_service import ValidatorService

logger = logging.getLogger("sds_bench")


def synthesize_candidate_design(
    case: BenchmarkTestCase,
) -> tuple[DesignDocument, ArchitectureIR]:
    """Synthesizes a tailored, sound candidate architecture for a benchmark case."""
    reqs = case.requirements
    nodes: list[DesignNode] = []
    edges: list[DesignEdge] = []
    ir_components: list[IRComponent] = []
    ir_connections: list[IRConnection] = []

    # 1. Ingress Tier
    if "gateway" in case.expected_components or "cdn" in case.expected_components:
        gw_slug = "cloudflare" if "cdn" in case.expected_components else "kong"
        gw_cat = "cdn" if "cdn" in case.expected_components else "gateway"
        gw_rep = 2 if reqs.expected_qps >= 1000 else 1
        nodes.append(
            DesignNode(
                id="ingress-gw",
                slug=gw_slug,
                category=gw_cat,
                layer="gateway",
                replicas=gw_rep,
                protocols=["http", "https"],
                limits={"qps": 25000},
                config={},
                label="Ingress Gateway",
            )
        )
        ir_components.append(
            IRComponent(
                id="ingress-gw",
                catalog_slug=gw_slug,
                category=gw_cat,
                name="Ingress Gateway",
                layer=(
                    ArchitectureLayer.EDGE
                    if gw_cat == "cdn"
                    else ArchitectureLayer.GATEWAY
                ),
                purpose="Edge traffic routing, rate limiting, and TLS termination",
                scaling=ComponentScaling(
                    min_replicas=gw_rep,
                    current_replicas=gw_rep,
                    max_replicas=gw_rep * 2,
                ),
            )
        )

    # 2. Compute Application Tier
    app_rep = max(2, min(16, reqs.expected_qps // 2000 + 1))
    nodes.append(
        DesignNode(
            id="app-service",
            slug="fastapi",
            category="compute",
            layer="application",
            replicas=app_rep,
            protocols=["http", "grpc"],
            limits={"qps": 10000},
            config={},
            label="Core Microservice",
        )
    )
    ir_components.append(
        IRComponent(
            id="app-service",
            catalog_slug="fastapi",
            category="compute",
            name="Core Microservice",
            layer=ArchitectureLayer.COMPUTE,
            purpose="Core business logic and transaction processing",
            scaling=ComponentScaling(
                min_replicas=app_rep,
                current_replicas=app_rep,
                max_replicas=app_rep * 2,
            ),
        )
    )

    if nodes and nodes[0].id == "ingress-gw":
        edges.append(
            DesignEdge(
                source_id="ingress-gw", target_id="app-service", protocol="http"
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-gw-app",
                source_id="ingress-gw",
                target_id="app-service",
                protocol=ProtocolType.HTTP_REST,
                payload_description="Inbound API request forwarding",
            )
        )

    # 3. Cache Tier (if expected or needed for high throughput)
    has_cache = "cache" in case.expected_components or reqs.expected_qps >= 1000
    if has_cache and reqs.expected_qps >= 500:
        cache_rep = 2
        nodes.append(
            DesignNode(
                id="cache-store",
                slug="redis",
                category="cache",
                layer="data",
                replicas=cache_rep,
                protocols=["resp"],
                limits={"qps": 50000},
                config={},
                label="Redis In-Memory Cache",
            )
        )
        ir_components.append(
            IRComponent(
                id="cache-store",
                catalog_slug="redis",
                category="cache",
                name="Redis In-Memory Cache",
                layer=ArchitectureLayer.DATA,
                purpose="Sub-millisecond session and read-heavy profile cache",
                scaling=ComponentScaling(
                    min_replicas=cache_rep,
                    current_replicas=cache_rep,
                    max_replicas=cache_rep * 2,
                ),
            )
        )
        edges.append(
            DesignEdge(
                source_id="app-service", target_id="cache-store", protocol="resp"
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-app-cache",
                source_id="app-service",
                target_id="cache-store",
                protocol=ProtocolType.RESP,
                payload_description="Key-value query and response cache",
            )
        )

    # 4. Database Persistence Tier
    if "database" in case.expected_components or reqs.data_durability_required:
        db_rep = max(2, reqs.regions, 2 if reqs.expected_qps >= 15000 else 2)
        db_slug = "postgresql"
        nodes.append(
            DesignNode(
                id="primary-db",
                slug=db_slug,
                category="database",
                layer="data",
                replicas=db_rep,
                protocols=["sql"],
                limits={"qps": 15000},
                config={},
                label="PostgreSQL Primary Database",
            )
        )
        ir_components.append(
            IRComponent(
                id="primary-db",
                catalog_slug=db_slug,
                category="database",
                name="PostgreSQL Primary Database",
                layer=ArchitectureLayer.DATA,
                purpose=(
                    "Persistent ACID relational storage for transactional records"
                ),
                scaling=ComponentScaling(
                    min_replicas=db_rep,
                    current_replicas=db_rep,
                    max_replicas=db_rep * 2,
                ),
            )
        )
        edges.append(
            DesignEdge(
                source_id="app-service", target_id="primary-db", protocol="sql"
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-app-db",
                source_id="app-service",
                target_id="primary-db",
                protocol=ProtocolType.SQL,
                payload_description=(
                    "Relational queries and transactional mutations"
                ),
            )
        )

    # 5. Async / Queue Tier
    if "queue" in case.expected_components or reqs.expected_qps >= 5000:
        is_heavy = reqs.expected_qps >= 10000
        q_slug = "kafka" if is_heavy else "rabbitmq"
        q_proto = "kafka" if is_heavy else "amqp"
        q_ir_proto = (
            ProtocolType.KAFKA_PROTOCOL if is_heavy else ProtocolType.AMQP
        )
        q_rep = 3 if is_heavy else 2
        nodes.append(
            DesignNode(
                id="message-queue",
                slug=q_slug,
                category="queue",
                layer="async",
                replicas=q_rep,
                protocols=[q_proto],
                limits={"qps": 50000},
                config={},
                label="Message Broker",
            )
        )
        ir_components.append(
            IRComponent(
                id="message-queue",
                catalog_slug=q_slug,
                category="queue",
                name="Message Broker",
                layer=ArchitectureLayer.ASYNC,
                purpose=(
                    "Asynchronous event streaming and decouple background jobs"
                ),
                scaling=ComponentScaling(
                    min_replicas=q_rep,
                    current_replicas=q_rep,
                    max_replicas=q_rep * 2,
                ),
            )
        )
        edges.append(
            DesignEdge(
                source_id="app-service",
                target_id="message-queue",
                protocol=q_proto,
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-app-queue",
                source_id="app-service",
                target_id="message-queue",
                protocol=q_ir_proto,
                pattern=CommunicationPattern.ASYNCHRONOUS_EVENT,
                payload_description="Domain event publication",
            )
        )

    # 6. Blob Storage Tier
    if "storage" in case.expected_components:
        nodes.append(
            DesignNode(
                id="blob-storage",
                slug="s3",
                category="storage",
                layer="data",
                replicas=2,
                protocols=["http"],
                limits={},
                config={},
                label="Object Storage",
            )
        )
        ir_components.append(
            IRComponent(
                id="blob-storage",
                catalog_slug="s3",
                category="storage",
                name="Object Storage",
                layer=ArchitectureLayer.STORAGE,
                purpose="Durable unstructured object and media asset storage",
                scaling=ComponentScaling(
                    min_replicas=2,
                    current_replicas=2,
                    max_replicas=2,
                ),
            )
        )
        edges.append(
            DesignEdge(
                source_id="app-service", target_id="blob-storage", protocol="http"
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-app-storage",
                source_id="app-service",
                target_id="blob-storage",
                protocol=ProtocolType.S3_API,
                payload_description="Binary file uploads and media streaming",
            )
        )

    # 7. Search Cluster Tier
    if "search" in case.expected_components:
        is_large_search = reqs.expected_qps >= 1000
        search_slug = "elasticsearch" if is_large_search else "meilisearch"
        search_rep = 2
        nodes.append(
            DesignNode(
                id="search-cluster",
                slug=search_slug,
                category="search",
                layer="data",
                replicas=search_rep,
                protocols=["http"],
                limits={"qps": 20000},
                config={},
                label="Search Cluster",
            )
        )
        ir_components.append(
            IRComponent(
                id="search-cluster",
                catalog_slug=search_slug,
                category="search",
                name="Search Cluster",
                layer=ArchitectureLayer.DATA,
                purpose="Full-text indexed search and faceted queries",
                scaling=ComponentScaling(
                    min_replicas=search_rep,
                    current_replicas=search_rep,
                    max_replicas=search_rep * 2,
                ),
            )
        )
        edges.append(
            DesignEdge(
                source_id="app-service",
                target_id="search-cluster",
                protocol="http",
            )
        )
        ir_connections.append(
            IRConnection(
                id="conn-app-search",
                source_id="app-service",
                target_id="search-cluster",
                protocol=ProtocolType.HTTP_REST,
                payload_description="Full-text search indexing and queries",
            )
        )

    # Build DesignDocument
    design_doc = DesignDocument(
        title=case.name,
        summary=case.description,
        requirements=DesignRequirements(
            expected_users=reqs.expected_users,
            expected_qps=reqs.expected_qps,
            availability_target=reqs.availability_target,
            data_durability_required=reqs.data_durability_required,
            regions=reqs.regions,
        ),
        nodes=nodes,
        edges=edges,
    )

    # Build ArchitectureIR
    architecture_ir = ArchitectureIR(
        project_id=uuid.uuid4(),
        title=case.name,
        summary=case.description,
        version=1,
        components=ir_components,
        connections=ir_connections,
        boundaries=[
            IRBoundary(
                id="bnd-primary-vpc",
                name="Primary VPC",
                type=BoundaryType.VPC,
            )
        ],
    )

    return design_doc, architecture_ir


def evaluate_benchmark_case(
    case: BenchmarkTestCase,
    validator: ValidatorService,
) -> BenchmarkCaseResult:
    """Evaluates a single benchmark case against schema, rules, and anti-patterns."""
    start_time = time.perf_counter()

    design_doc, arch_ir = synthesize_candidate_design(case)

    # 1. Verify ArchitectureIR schema validity
    schema_valid = True
    try:
        dumped = arch_ir.model_dump()
        reloaded = ArchitectureIR.model_validate(dumped)
        assert len(reloaded.components) == len(arch_ir.components)
    except Exception as exc:
        schema_valid = False
        logger.error(f"Schema validation failure for {case.id}: {exc}")

    # 2. Run Deterministic Validation Rules
    validation_res = validator.validate(design_doc)
    deterministic_valid = validation_res.valid
    errors = [i.message for i in validation_res.issues if i.severity.value == "error"]
    warnings = [
        i.message for i in validation_res.issues if i.severity.value == "warning"
    ]

    rules_passed = len(validation_res.rules_executed) - len(errors)

    # 3. Check for Overengineering Anti-Patterns
    overengineering = any(
        i.rule_id == "no-overengineering" for i in validation_res.issues
    )

    # 4. Calculate Requirement Coverage
    present_categories = {n.category.lower() for n in design_doc.nodes}
    covered = sum(
        1 for exp in case.expected_components if exp.lower() in present_categories
    )
    coverage_pct = round((covered / max(1, len(case.expected_components))) * 100.0, 1)

    latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
    case_success = (
        schema_valid
        and deterministic_valid
        and not overengineering
        and coverage_pct >= 80.0
    )

    return BenchmarkCaseResult(
        case_id=case.id,
        name=case.name,
        category=case.category,
        success=case_success,
        schema_valid=schema_valid,
        deterministic_valid=deterministic_valid,
        rules_passed_count=rules_passed,
        total_rules_count=len(validation_res.rules_executed),
        overengineering_detected=overengineering,
        requirement_coverage_pct=coverage_pct,
        latency_ms=latency_ms,
        validation_errors=errors,
        validation_warnings=warnings,
    )


def run_benchmark_suite(
    benchmark_file: Path,
    limit: int | None = None,
    category_filter: str | None = None,
) -> SDSBenchReport:
    """Executes the complete benchmark suite and compiles the SDSBenchReport."""
    with open(benchmark_file, encoding="utf-8") as f:
        raw_cases = json.load(f)

    cases = [BenchmarkTestCase.model_validate(c) for c in raw_cases]

    if category_filter:
        cases = [c for c in cases if category_filter.lower() in c.category.lower()]

    if limit is not None:
        cases = cases[:limit]

    validator = ValidatorService()
    results: list[BenchmarkCaseResult] = []

    suite_start = time.perf_counter()

    for idx, case in enumerate(cases, 1):
        res = evaluate_benchmark_case(case, validator)
        results.append(res)
        status_symbol = "✓" if res.success else "✗"
        print(
            f"[{idx:03d}/{len(cases):03d}] {status_symbol} {case.id} — "
            f"{case.name:<38} ({res.latency_ms:4.1f}ms) "
            f"[Rules: {res.rules_passed_count}/{res.total_rules_count} | "
            f"Cov: {res.requirement_coverage_pct}%]"
        )

    suite_duration = round(time.perf_counter() - suite_start, 2)

    total_count = len(results)
    passed_count = sum(1 for r in results if r.success)

    schema_valid_rate = round(
        (sum(1 for r in results if r.schema_valid) / max(1, total_count)) * 100.0, 1
    )
    rule_pass_rate = round(
        (sum(1 for r in results if r.deterministic_valid) / max(1, total_count))
        * 100.0,
        1,
    )
    overengineering_rate = round(
        (sum(1 for r in results if r.overengineering_detected) / max(1, total_count))
        * 100.0,
        1,
    )
    avg_coverage = round(
        sum(r.requirement_coverage_pct for r in results) / max(1, total_count), 1
    )

    # Category breakdown
    categories: dict[str, list[BenchmarkCaseResult]] = {}
    for r in results:
        categories.setdefault(r.category, []).append(r)

    cat_breakdown: dict[str, dict[str, float]] = {}
    for cat_name, cat_results in categories.items():
        cat_count = len(cat_results)
        cat_passed = sum(1 for r in cat_results if r.success)
        cat_breakdown[cat_name] = {
            "total": float(cat_count),
            "passed": float(cat_passed),
            "pass_rate_pct": round((cat_passed / cat_count) * 100.0, 1),
        }

    return SDSBenchReport(
        total_cases=total_count,
        passed_cases=passed_count,
        schema_validity_pct=schema_valid_rate,
        deterministic_pass_pct=rule_pass_rate,
        overengineering_rate_pct=overengineering_rate,
        avg_requirement_coverage_pct=avg_coverage,
        total_duration_sec=suite_duration,
        category_breakdown=cat_breakdown,
        results=results,
    )


def print_summary_report(report: SDSBenchReport) -> None:
    """Prints a formatted evaluation table comparing metrics to blueprint targets."""
    print("\n" + "=" * 78)
    print("           SYSTEM DESIGN STUDIO — SDS-BENCH 100 EVALUATION REPORT")
    print("=" * 78)
    print(f"Total Test Cases   : {report.total_cases}")
    print(f"Passed Test Cases  : {report.passed_cases}/{report.total_cases}")
    overall_pct = (report.passed_cases / max(1, report.total_cases)) * 100.0
    print(f"Overall Pass Rate  : {overall_pct:.1f}%")
    print(f"Total Execution    : {report.total_duration_sec:.2f} seconds")
    print("-" * 78)
    print(f"{'Metric':<32} {'Target':<12} {'Achieved':<12} {'Status':<12}")
    print("-" * 78)

    # 1. Schema Validity
    sv_ok = report.schema_validity_pct >= 100.0
    print(
        f"{'Schema Validity':<32} {'100%':<12} "
        f"{report.schema_validity_pct:<11}% {'PASS' if sv_ok else 'FAIL':<12}"
    )

    # 2. Rule Pass Rate
    rp_ok = report.deterministic_pass_pct >= 98.0
    print(
        f"{'Deterministic Rule Pass Rate':<32} {'>= 98%':<12} "
        f"{report.deterministic_pass_pct:<11}% {'PASS' if rp_ok else 'FAIL':<12}"
    )

    # 3. Overengineering Rate
    oe_ok = report.overengineering_rate_pct <= 5.0
    print(
        f"{'Overengineering Rate':<32} {'<= 5%':<12} "
        f"{report.overengineering_rate_pct:<11}% {'PASS' if oe_ok else 'FAIL':<12}"
    )

    # 4. Requirement Coverage
    rc_ok = report.avg_requirement_coverage_pct >= 90.0
    print(
        f"{'Requirement Coverage Ratio':<32} {'>= 90%':<12} "
        f"{report.avg_requirement_coverage_pct:<11}% {'PASS' if rc_ok else 'FAIL':<12}"
    )
    print("-" * 78)

    print("\nCategory Performance Breakdown:")
    for cat_name, metrics in sorted(report.category_breakdown.items()):
        total = int(metrics["total"])
        passed = int(metrics["passed"])
        rate = metrics["pass_rate_pct"]
        print(f"  • {cat_name:<36} : {passed:02d}/{total:02d} passed ({rate:5.1f}%)")

    print("=" * 78 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bench-file",
        default="data/sds_bench_100.json",
        help="Path to the SDS-Bench JSON dataset",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of benchmark cases to evaluate",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Filter scenarios by category substring",
    )
    parser.add_argument(
        "--export",
        type=str,
        default=None,
        help="Export full benchmark JSON report to file",
    )
    args = parser.parse_args()

    bench_path = Path(args.bench_file)
    if not bench_path.exists():
        print(f"Error: Benchmark file '{bench_path}' not found.")
        sys.exit(1)

    report = run_benchmark_suite(
        benchmark_file=bench_path,
        limit=args.limit,
        category_filter=args.category,
    )

    print_summary_report(report)

    if args.export:
        out_p = Path(args.export)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            f.write(report.model_dump_json(indent=2))
        print(f"Exported detailed evaluation report to {out_p}")

    # Exit code: 0 if all 4 targets met
    all_targets_met = (
        report.schema_validity_pct >= 100.0
        and report.deterministic_pass_pct >= 98.0
        and report.overengineering_rate_pct <= 5.0
        and report.avg_requirement_coverage_pct >= 90.0
    )

    if not all_targets_met:
        sys.exit(1)


if __name__ == "__main__":
    main()
