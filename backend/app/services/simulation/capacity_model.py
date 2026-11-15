"""Mathematical Workload Capacity & Resource Sizing Model.

Implements explicit analytical workload math (Section 6.1 of the Technical Blueprint),
eliminating arbitrary user-count fallacies.
"""

from typing import Any

from app.schemas.capacity import (
    ArchitectureCapacityReport,
    ComponentCapacitySpec,
    WorkloadInput,
    WorkloadMetrics,
)


def calculate_workload_metrics(workload: WorkloadInput) -> WorkloadMetrics:
    """Derive quantitative traffic, throughput, and memory requirements."""
    # 1. Daily Active Users (DAU)
    dau = max(1, int(workload.registered_users * workload.active_user_ratio))

    # 2. Peak Concurrent Users (PCU)
    pcu = max(1, int(dau * workload.concurrency_ratio))

    # 3. Peak Request Rate (RPS)
    peak_rps = round((pcu * workload.actions_per_minute) / 60.0, 2)
    peak_rps = max(1.0, peak_rps)

    # 4. Read vs Write Breakdown
    read_rps = round(peak_rps * workload.read_ratio, 2)
    write_rps = round(peak_rps * (1.0 - workload.read_ratio), 2)

    # 5. Database Read/Write Throughput with Cache Offloading
    db_read_rps = round(read_rps * (1.0 - workload.cache_hit_rate), 2)
    db_write_rps = write_rps

    # 6. Working Set RAM (active records + 25% headroom)
    active_entities = max(100, int(dau * 1.5))
    entity_bytes = active_entities * (workload.avg_entity_size_kb * 1024)
    working_set_bytes = entity_bytes * 1.25
    working_set_memory_gb = max(0.5, round(working_set_bytes / (1024**3), 2))

    # 7. Monthly Aggregates (assuming 12 active hours/day over 30 days)
    daily_requests = int(pcu * (workload.actions_per_minute / 60.0) * 3600 * 12)
    monthly_requests = max(1000, daily_requests * 30)

    # Egress in Gigabytes
    total_payload_kb = monthly_requests * workload.avg_payload_size_kb
    monthly_egress_gb = max(1.0, round(total_payload_kb / (1024 * 1024), 2))

    return WorkloadMetrics(
        dau=dau,
        peak_concurrent_users=pcu,
        peak_rps=peak_rps,
        read_rps=read_rps,
        write_rps=write_rps,
        db_read_rps=db_read_rps,
        db_write_rps=db_write_rps,
        working_set_memory_gb=working_set_memory_gb,
        monthly_egress_gb=monthly_egress_gb,
        monthly_requests=monthly_requests,
    )


def calculate_architecture_capacity(
    design_nodes: list[Any],
    workload: WorkloadInput | None = None,
) -> ArchitectureCapacityReport:
    """Analyze architecture nodes against the analytical workload model."""
    if workload is None:
        workload = WorkloadInput()

    metrics = calculate_workload_metrics(workload)
    specs: list[ComponentCapacitySpec] = []

    bottleneck_id: str | None = None
    min_headroom = float("inf")

    total_vcpu = 0.0
    total_ram = 0.0

    for node in design_nodes:
        node_id = getattr(node, "id", str(node))
        slug = getattr(node, "slug", "unknown").lower()
        cat = getattr(node, "category", "compute").lower()
        declared_replicas = max(1, getattr(node, "replicas", 1))

        # Determine target demand QPS based on tier
        if cat in {"gateway", "cdn", "load_balancer"}:
            demand_qps = metrics.peak_rps
            capacity_per_replica = 10_000.0
            unit_vcpu = 2.0
            unit_ram = 4.0
        elif cat in {"compute", "application", "service"}:
            demand_qps = metrics.peak_rps
            capacity_per_replica = 2_500.0
            unit_vcpu = 4.0
            unit_ram = 8.0
        elif cat == "cache":
            demand_qps = metrics.read_rps
            capacity_per_replica = 40_000.0
            unit_vcpu = 2.0
            unit_ram = max(
                4.0, round(metrics.working_set_memory_gb / declared_replicas, 1)
            )
        elif cat == "database":
            demand_qps = metrics.db_read_rps + metrics.db_write_rps
            capacity_per_replica = 3_000.0
            unit_vcpu = 4.0
            unit_ram = max(8.0, round(metrics.working_set_memory_gb * 0.75, 1))
        elif cat in {"queue", "streaming"}:
            demand_qps = metrics.write_rps
            capacity_per_replica = 25_000.0
            unit_vcpu = 4.0
            unit_ram = 16.0
        else:
            demand_qps = max(1.0, metrics.peak_rps * 0.2)
            capacity_per_replica = 5_000.0
            unit_vcpu = 1.0
            unit_ram = 2.0

        # Calculate recommended replicas to sustain at least 50% safety headroom
        needed_capacity = demand_qps * 1.5
        recommended_replicas = max(
            declared_replicas, int(needed_capacity / capacity_per_replica) + 1
        )

        total_supported_qps = recommended_replicas * capacity_per_replica
        headroom_pct = round(
            ((total_supported_qps - demand_qps) / demand_qps) * 100.0, 1
        )

        total_vcpu += recommended_replicas * unit_vcpu
        total_ram += recommended_replicas * unit_ram

        if headroom_pct < min_headroom:
            min_headroom = headroom_pct
            bottleneck_id = node_id

        specs.append(
            ComponentCapacitySpec(
                component_id=node_id,
                slug=slug,
                category=cat,
                recommended_replicas=recommended_replicas,
                recommended_vcpu=round(unit_vcpu, 1),
                recommended_ram_gb=round(unit_ram, 1),
                max_supported_qps=round(total_supported_qps, 1),
                headroom_pct=headroom_pct,
            )
        )

    system_headroom = min_headroom if min_headroom != float("inf") else 50.0

    return ArchitectureCapacityReport(
        workload=workload,
        metrics=metrics,
        components=specs,
        total_recommended_vcpu=round(total_vcpu, 1),
        total_recommended_ram_gb=round(total_ram, 1),
        bottleneck_component_id=bottleneck_id,
        system_headroom_pct=round(system_headroom, 1),
    )
