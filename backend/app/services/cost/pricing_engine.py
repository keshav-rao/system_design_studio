"""Multi-Cloud Resource-Based Pricing Engine.

Implements rigorous resource-to-provider cost estimation (Section 6.2 of the
Technical Blueprint) mapping hardware specs and workload to concrete provider
formulas (AWS, GCP, Azure, and Self-Hosted/Bare Metal).
"""

from typing import Any

from app.schemas.capacity import WorkloadInput
from app.schemas.cost import (
    ArchitectureCostReport,
    CloudProvider,
    ComponentCostItem,
    ProviderCostComparison,
)
from app.services.simulation.capacity_model import calculate_workload_metrics

_HOURS_PER_MONTH = 730.0

# Rate Cards (standard US regions)
_PROVIDER_RATES = {
    CloudProvider.AWS.value: {
        "vcpu_hr": 0.04032,
        "ram_gb_hr": 0.00504,
        "db_vcpu_hr": 0.0750,
        "db_storage_gb_mo": 0.115,
        "cache_gb_hr": 0.0150,
        "blob_storage_gb_mo": 0.023,
        "egress_gb": 0.090,
    },
    CloudProvider.GCP.value: {
        "vcpu_hr": 0.03800,
        "ram_gb_hr": 0.00480,
        "db_vcpu_hr": 0.0700,
        "db_storage_gb_mo": 0.110,
        "cache_gb_hr": 0.0140,
        "blob_storage_gb_mo": 0.020,
        "egress_gb": 0.085,
    },
    CloudProvider.AZURE.value: {
        "vcpu_hr": 0.04100,
        "ram_gb_hr": 0.00510,
        "db_vcpu_hr": 0.0780,
        "db_storage_gb_mo": 0.118,
        "cache_gb_hr": 0.0160,
        "blob_storage_gb_mo": 0.022,
        "egress_gb": 0.087,
    },
    CloudProvider.SELF_HOSTED.value: {
        "vcpu_hr": 0.01200,
        "ram_gb_hr": 0.00180,
        "db_vcpu_hr": 0.0150,
        "db_storage_gb_mo": 0.035,
        "cache_gb_hr": 0.0030,
        "blob_storage_gb_mo": 0.008,
        "egress_gb": 0.010,
    },
}


def calculate_cost_report(
    design_nodes: list[Any],
    workload: WorkloadInput | None = None,
    provider: CloudProvider = CloudProvider.AWS,
) -> ArchitectureCostReport:
    """Compute detailed resource pricing breakdown and FinOps recommendations."""
    if workload is None:
        workload = WorkloadInput()

    metrics = calculate_workload_metrics(workload)
    rates = _PROVIDER_RATES.get(
        provider.value, _PROVIDER_RATES[CloudProvider.AWS.value]
    )

    items: list[ComponentCostItem] = []
    compute_total = 0.0
    database_total = 0.0
    cache_total = 0.0
    storage_total = 0.0

    has_cache = False
    has_cdn = False

    for node in design_nodes:
        node_id = getattr(node, "id", str(node))
        slug = getattr(node, "slug", "unknown").lower()
        cat = getattr(node, "category", "compute").lower()
        replicas = max(1, getattr(node, "replicas", 1))

        if cat == "cache":
            has_cache = True
        if cat in {"cdn", "edge"}:
            has_cdn = True

        # Sizing specs
        if cat in {"compute", "application", "service"}:
            vcpu = 4.0
            ram_gb = 8.0
            compute_cost = (
                replicas
                * (vcpu * rates["vcpu_hr"] + ram_gb * rates["ram_gb_hr"])
                * _HOURS_PER_MONTH
            )
            storage_cost = replicas * 20.0 * rates["db_storage_gb_mo"]
            compute_total += compute_cost
        elif cat == "database":
            vcpu = 4.0
            ram_gb = max(8.0, round(metrics.working_set_memory_gb * 0.75, 1))
            compute_cost = (
                replicas
                * (vcpu * rates["db_vcpu_hr"] + ram_gb * rates["ram_gb_hr"])
                * _HOURS_PER_MONTH
            )
            db_storage_gb = max(100.0, metrics.working_set_memory_gb * 10.0)
            storage_cost = db_storage_gb * rates["db_storage_gb_mo"]
            database_total += compute_cost + storage_cost
        elif cat == "cache":
            vcpu = 2.0
            ram_gb = max(
                4.0, round(metrics.working_set_memory_gb / replicas, 1)
            )
            compute_cost = (
                replicas * (ram_gb * rates["cache_gb_hr"]) * _HOURS_PER_MONTH
            )
            storage_cost = 0.0
            cache_total += compute_cost
        elif cat in {"storage", "blob"}:
            vcpu = 1.0
            ram_gb = 2.0
            compute_cost = 0.0
            storage_cost = 500.0 * rates["blob_storage_gb_mo"]
            storage_total += storage_cost
        else:
            vcpu = 2.0
            ram_gb = 4.0
            compute_cost = (
                replicas
                * (vcpu * rates["vcpu_hr"] + ram_gb * rates["ram_gb_hr"])
                * _HOURS_PER_MONTH
            )
            storage_cost = replicas * 10.0 * rates["db_storage_gb_mo"]
            compute_total += compute_cost

        total_item_usd = compute_cost + storage_cost

        items.append(
            ComponentCostItem(
                component_id=node_id,
                slug=slug,
                category=cat,
                replicas=replicas,
                vcpu_per_replica=round(vcpu, 1),
                ram_gb_per_replica=round(ram_gb, 1),
                monthly_compute_usd=round(compute_cost, 2),
                monthly_storage_usd=round(storage_cost, 2),
                monthly_total_usd=round(total_item_usd, 2),
            )
        )

    # Network egress cost
    egress_total = round(metrics.monthly_egress_gb * rates["egress_gb"], 2)
    grand_total = round(
        compute_total
        + database_total
        + cache_total
        + storage_total
        + egress_total,
        2,
    )

    # Multi-provider comparison matrix
    provider_comparisons: dict[str, ProviderCostComparison] = {}
    for prov_key, prov_rates in _PROVIDER_RATES.items():
        p_comp = compute_total * (prov_rates["vcpu_hr"] / rates["vcpu_hr"])
        p_db = database_total * (prov_rates["db_vcpu_hr"] / rates["db_vcpu_hr"])
        p_cache = cache_total * (
            prov_rates["cache_gb_hr"] / rates["cache_gb_hr"]
        )
        p_stor = storage_total * (
            prov_rates["blob_storage_gb_mo"] / rates["blob_storage_gb_mo"]
        )
        p_egress = round(metrics.monthly_egress_gb * prov_rates["egress_gb"], 2)
        p_total = round(p_comp + p_db + p_cache + p_stor + p_egress, 2)

        cat_costs = {
            "Compute": p_comp,
            "Database": p_db,
            "Cache": p_cache,
            "Storage": p_stor,
            "Network Egress": p_egress,
        }
        driver = max(cat_costs, key=cat_costs.get)

        provider_comparisons[prov_key] = ProviderCostComparison(
            provider=prov_key,
            monthly_total_usd=p_total,
            compute_usd=round(p_comp, 2),
            database_usd=round(p_db, 2),
            cache_usd=round(p_cache, 2),
            storage_usd=round(p_stor, 2),
            egress_usd=p_egress,
            primary_cost_driver=driver,
        )

    # Serverless equivalent cost estimate
    request_charge = (metrics.monthly_requests / 1_000_000.0) * 0.20
    duration_charge = (
        (metrics.monthly_requests * 0.15) * 0.5 * 0.0000166667
    )
    serverless_db = min(database_total * 0.85, 80.0 + (metrics.db_write_rps * 1.5))
    serverless_total = round(
        request_charge + duration_charge + serverless_db + egress_total, 2
    )

    # Cost drivers
    drivers: list[str] = []
    pct_map = {
        "Compute": (compute_total / max(1.0, grand_total)) * 100,
        "Database": (database_total / max(1.0, grand_total)) * 100,
        "Network Egress": (egress_total / max(1.0, grand_total)) * 100,
        "Cache": (cache_total / max(1.0, grand_total)) * 100,
        "Storage": (storage_total / max(1.0, grand_total)) * 100,
    }
    for cat_name, pct in sorted(pct_map.items(), key=lambda x: x[1], reverse=True):
        if pct >= 15.0:
            drivers.append(
                f"{cat_name} accounts for {pct:.1f}% of monthly expenditure."
            )

    # FinOps recommendations
    recs: list[str] = []
    if not has_cache and database_total > 200.0:
        savings = round(database_total * 0.35, 0)
        recs.append(
            f"Deploy in-memory cache to save ~${savings:.0f}/mo in DB scaling."
        )
    if not has_cdn and egress_total > 150.0:
        savings = round(egress_total * 0.65, 0)
        recs.append(
            f"Add a CDN edge layer to save ~${savings:.0f}/mo in origin egress."
        )
    if compute_total > 300.0:
        savings = round(compute_total * 0.20, 0)
        recs.append(
            f"Adopt ARM64 / Graviton3 instances for ~${savings:.0f}/mo savings."
        )
    if serverless_total < grand_total * 0.70:
        savings = round(grand_total - serverless_total, 0)
        recs.append(
            f"Lightweight workload: Serverless could save ~${savings:.0f}/mo."
        )

    if not recs:
        recs.append("Architecture is cost-optimized for current workload bounds.")

    return ArchitectureCostReport(
        currency="USD",
        selected_provider=provider.value,
        workload_metrics=metrics,
        monthly_total_usd=grand_total,
        compute_total_usd=round(compute_total, 2),
        database_total_usd=round(database_total, 2),
        cache_total_usd=round(cache_total, 2),
        storage_total_usd=round(storage_total, 2),
        egress_total_usd=egress_total,
        serverless_monthly_total_usd=serverless_total,
        items=items,
        provider_comparison=provider_comparisons,
        primary_cost_drivers=drivers,
        finops_recommendations=recs,
    )
