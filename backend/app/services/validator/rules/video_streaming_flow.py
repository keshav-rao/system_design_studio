"""Checks essential media-ingestion and playback paths in video designs."""

from __future__ import annotations

import re

from app.schemas.validator import (
    DesignDocument,
    DesignNode,
    Severity,
    ValidationIssue,
)

RULE_ID = "video-streaming-flow"
_GENERIC_LABELS = {"data flow", "data", "request", "connection", "api"}


def _find(nodes: list[DesignNode], pattern: str) -> DesignNode | None:
    matcher = re.compile(pattern, re.IGNORECASE)
    return next(
        (
            node
            for node in nodes
            if matcher.search(f"{node.id} {node.slug} {node.label or ''}")
        ),
        None,
    )


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Report missing or misleading links in a video upload/playback design."""
    nodes = design.nodes
    video_design = any(
        re.search(
            r"\b(?:transcod\w*|video\s+streaming|hls|mpeg[- ]?dash|youtube)\b",
            f"{n.id} {n.slug} {n.label or ''}",
            re.IGNORECASE,
        )
        for n in nodes
    )
    if not video_design:
        return []

    issues: list[ValidationIssue] = []
    by_id = {node.id: node for node in nodes}
    edge_pairs = {(edge.source_id, edge.target_id) for edge in design.edges}

    cdn = _find(nodes, r"(^|\b)(cdn|cloudfront)(\b|$)")
    raw = _find(nodes, r"raw.*(video|media|object)|original.*(video|media)")
    if cdn and raw and any(cdn.id in pair and raw.id in pair for pair in edge_pairs):
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.ERROR,
                message=(
                    "The CDN is connected to private raw uploads; only published "
                    "renditions belong on the playback origin path."
                ),
                node_ids=[cdn.id, raw.id],
                edge_ids=[
                    f"{a}->{b}"
                    for a, b in edge_pairs
                    if cdn.id in (a, b) and raw.id in (a, b)
                ],
                suggestion=(
                    "Remove the raw-storage/CDN link. Connect the CDN only to "
                    "published HLS/DASH storage and the viewer client."
                ),
            )
        )

    for edge in design.edges:
        if not edge.label or edge.label.strip().lower() in _GENERIC_LABELS:
            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity=Severity.WARNING,
                    message=(
                        f"Connection {edge.source_id} → {edge.target_id} does not "
                        "explain the payload or event."
                    ),
                    node_ids=[edge.source_id, edge.target_id],
                    edge_ids=[f"{edge.source_id}->{edge.target_id}"],
                    suggestion=(
                        "Label the connection with the actual request, media object, "
                        "event, or response it carries."
                    ),
                )
            )

    catalog = _find(nodes, r"postgresql|main.?db|catalog database|authoritative catalog")
    if not catalog or not re.search(
        r"authoritative|system of record", catalog.rationale or "", re.IGNORECASE
    ):
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.WARNING,
                message=(
                    "The authoritative owner for user, channel, and video catalog "
                    "records is not explicit."
                ),
                node_ids=[catalog.id] if catalog else [],
                suggestion=(
                    "Name one authoritative catalog store and describe which "
                    "service-owned schemas it contains."
                ),
            )
        )

    derived_patterns = {
        "redis-cache": r"derived|evictable|rebuildable",
        "elasticsearch": r"derived|rebuildable|projection",
        "clickhouse-olap": r"derived|rebuildable|aggregate",
    }
    for node in nodes:
        marker = derived_patterns.get(node.slug)
        if marker and not re.search(marker, node.rationale or "", re.IGNORECASE):
            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity=Severity.WARNING,
                    message=(
                        f"{node.label or node.slug} is not identified as a derived "
                        "store."
                    ),
                    node_ids=[node.id],
                    suggestion=(
                        "State that this data is derived and can be rebuilt or "
                        "evicted from its authoritative source."
                    ),
                )
            )

    upload = _find(nodes, r"upload service")
    client = _find(nodes, r"mobile-web-client|mobile app|web app|viewer client")
    broker = _find(nodes, r"event broker|kafka|event stream")
    worker = _find(nodes, r"transcoding worker|transcoding service")
    packager = _find(nodes, r"packaging|manifest generator")
    published = _find(nodes, r"published object storage|transcoded object storage")
    required = [
        ("upload service", upload),
        ("client", client),
        ("event broker", broker),
        ("transcoding worker", worker),
        ("packaging/manifest generator", packager),
        ("published media storage", published),
        ("CDN", cdn),
    ]
    missing = [name for name, node in required if node is None]
    if missing:
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.ERROR,
                message=(
                    "Video architecture is missing essential pipeline components: "
                    + ", ".join(missing)
                ),
                node_ids=[],
                suggestion=(
                    "Show the client, upload API, event broker, transcoding and "
                    "packaging workers, published media store, and CDN."
                ),
            )
        )
    else:
        raw_storage = raw
        expected = [
            (upload.id, client.id),  # signed upload URL is returned to creator
            (client.id, raw_storage.id) if raw_storage else None,
            (raw_storage.id, broker.id) if raw_storage else None,
            (broker.id, worker.id),
            (worker.id, packager.id),
            (packager.id, published.id),
            (published.id, cdn.id),
            (cdn.id, client.id),
        ]
        for pair in expected:
            if pair and pair not in edge_pairs:
                source = by_id.get(pair[0])
                target = by_id.get(pair[1])
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity=Severity.ERROR,
                        message=(
                            f"Video workflow is missing "
                            f"{source.label or source.slug} → "
                            f"{target.label or target.slug}."
                        ),
                        node_ids=[pair[0], pair[1]],
                        edge_ids=[f"{pair[0]}->{pair[1]}"],
                        suggestion=(
                            "Connect the components and label the actual signed URL, "
                            "upload, event, job, rendition, origin fetch, or delivery "
                            "payload."
                        ),
                    )
                )

    return issues
