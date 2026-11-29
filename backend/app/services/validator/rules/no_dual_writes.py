"""Rule: no-dual-writes

Detects dual-write anti-patterns where an application service writes directly
and synchronously to both a primary database and an external secondary store
(such as a cache or search engine) without an intervening event bus or CDC mechanism.
"""

from collections import defaultdict

from app.schemas.validator import (
    DesignDocument,
    Severity,
    ValidationIssue,
)

RULE_ID = "no-dual-writes"


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Flag application components directly writing to database and cache/search."""
    issues: list[ValidationIssue] = []

    node_map = {n.id: n for n in design.nodes}
    writes_by_source: dict[str, list[str]] = defaultdict(list)

    for edge in design.edges:
        if edge.source_id in node_map and edge.target_id in node_map:
            label = (edge.label or "").lower()
            read_only = any(
                term in label for term in ("read", "query", "lookup", "fetch")
            ) and not any(
                term in label
                for term in ("write", "persist", "insert", "update", "save")
            )
            if not read_only:
                writes_by_source[edge.source_id].append(edge.target_id)

    for src_id, write_targets in writes_by_source.items():
        src_node = node_map[src_id]
        # Only inspect application / compute services
        if src_node.category.lower() not in {"compute", "application", "service"}:
            continue

        target_categories = [node_map[t].category.lower() for t in write_targets]
        has_db_target = "database" in target_categories
        has_cache_or_search = any(c in {"cache", "search"} for c in target_categories)

        if has_db_target and has_cache_or_search:
            db_targets = [
                t for t in write_targets if node_map[t].category.lower() == "database"
            ]
            aux_targets = [
                t
                for t in write_targets
                if node_map[t].category.lower() in {"cache", "search"}
            ]

            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity=Severity.INFO,
                    message=(
                        f"Dual-write hazard: Service '{src_node.label or src_id}' "
                        f"directly targets primary DB ({', '.join(db_targets)}) and "
                        f"secondary store ({', '.join(aux_targets)})."
                    ),
                    node_ids=[src_id] + db_targets + aux_targets,
                    suggestion=(
                        "To prevent data inconsistency during partial failures, "
                        "consider the Transactional Outbox pattern or Change Data "
                        "Capture (CDC) to update secondary stores asynchronously."
                    ),
                )
            )

    return issues
