"""Rule: read-write-split

When a design expects high scale (>= 15,000 QPS) with relational databases,
flags databases running on a single primary replica without read replicas.
"""

from app.schemas.validator import (
    DesignDocument,
    Severity,
    ValidationIssue,
)

RULE_ID = "read-write-split"
_HIGH_QPS_THRESHOLD = 15_000


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Flag relational databases without read-scaling under high QPS."""
    issues: list[ValidationIssue] = []
    reqs = design.requirements

    if reqs.expected_qps is None or reqs.expected_qps < _HIGH_QPS_THRESHOLD:
        return issues

    for node in design.nodes:
        if node.category.lower() == "database":
            # Check if replica count is 1
            if node.replicas <= 1:
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity=Severity.WARNING,
                        message=(
                            f"Database '{node.label or node.slug}' has only 1 replica "
                            f"under high workload ({reqs.expected_qps} QPS). Primary "
                            f"may suffer connection pool and I/O saturation."
                        ),
                        node_ids=[node.id],
                        suggestion=(
                            "Configure read replicas (replicas >= 2) and enable "
                            "read-write splitting (e.g. PgBouncer / RDS Proxy)."
                        ),
                    )
                )

    return issues
