"""Rule: no-overengineering

Detects heavy distributed streaming platforms or complex infrastructure
introduced for simple, low-throughput workloads (e.g. Kafka or Elasticsearch
when expected QPS < 1,000 and expected users < 10,000).
"""

from app.schemas.validator import (
    DesignDocument,
    Severity,
    ValidationIssue,
)

RULE_ID = "no-overengineering"

# Heavy distributed technologies that add high operational complexity
_HEAVY_BROKER_SLUGS = {
    "kafka",
    "apache-kafka",
    "pulsar",
    "apache-pulsar",
    "flink",
    "apache-flink",
}

_HEAVY_SEARCH_SLUGS = {
    "elasticsearch",
    "opensearch",
}

_LOW_QPS_THRESHOLD = 1_000
_LOW_USERS_THRESHOLD = 10_000


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Flag heavy distributed systems used on low-throughput workloads."""
    issues: list[ValidationIssue] = []
    reqs = design.requirements

    # If requirements specify low throughput
    is_low_scale = False
    if reqs.expected_qps is not None and reqs.expected_qps < _LOW_QPS_THRESHOLD:
        if reqs.expected_users is None or reqs.expected_users < _LOW_USERS_THRESHOLD:
            is_low_scale = True

    if not is_low_scale:
        return issues

    for node in design.nodes:
        slug = node.slug.lower()
        if slug in _HEAVY_BROKER_SLUGS:
            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity=Severity.WARNING,
                    message=(
                        f"Overengineering detected: Distributed streaming platform "
                        f"'{node.label or slug}' adds unnecessary operational "
                        f"complexity for a low workload (QPS={reqs.expected_qps})."
                    ),
                    node_ids=[node.id],
                    suggestion=(
                        "Replace Kafka/Pulsar with a lightweight queue (e.g. Redis "
                        "Streams, Celery, or AWS SQS) for simplicity and lower cost."
                    ),
                )
            )
        elif slug in _HEAVY_SEARCH_SLUGS:
            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity=Severity.INFO,
                    message=(
                        f"Potential overengineering: Dedicated search cluster "
                        f"'{node.label or slug}' introduced for low-scale workload."
                    ),
                    node_ids=[node.id],
                    suggestion=(
                        "For workloads under 1,000 QPS, PostgreSQL Full-Text Search "
                        "or pg_trgm often suffices without managing a separate cluster."
                    ),
                )
            )

    return issues
