"""Rule: no-sync-chain

Detects deep chains of synchronous service-to-service calls (> 3 hops).
Deep synchronous call chains lead to latency amplification, cascading timeouts,
and tight coupling.
"""

from collections import defaultdict

from app.schemas.validator import (
    DesignDocument,
    Severity,
    ValidationIssue,
)

RULE_ID = "no-sync-chain"
_MAX_SYNC_HOPS = 3

_SYNC_PROTOCOLS = {
    "http",
    "https",
    "rest",
    "grpc",
    "graphql",
    "rpc",
    "tcp",
    "sql",
    "postgres",
    "postgresql",
    "mysql",
    "jdbc",
    "resp",
    "redis",
}


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Flag synchronous call paths exceeding maximum recommended depth."""
    issues: list[ValidationIssue] = []

    # Map node categories and build synchronous adjacency graph
    node_map = {n.id: n for n in design.nodes}
    adj: dict[str, list[str]] = defaultdict(list)

    for edge in design.edges:
        proto = (edge.protocol or "").lower()
        # Default unlabeled edges between services to synchronous
        is_sync = proto in _SYNC_PROTOCOLS or not proto
        source = node_map.get(edge.source_id)
        target = node_map.get(edge.target_id)
        # Client requests and edge content delivery are separate user-facing
        # paths; chaining them into backend service latency creates false paths.
        crosses_user_boundary = source and source.layer.lower() in {"client", "edge"}
        reaches_user_boundary = target and target.layer.lower() in {"client", "edge"}
        if crosses_user_boundary or reaches_user_boundary:
            continue
        if is_sync and edge.source_id in node_map and edge.target_id in node_map:
            adj[edge.source_id].append(edge.target_id)

    # Find longest path using DFS with cycle prevention
    def dfs_longest_path(curr_id: str, visited: set[str], path: list[str]) -> list[str]:
        longest = path
        for nxt in adj.get(curr_id, []):
            if nxt not in visited:
                sub = dfs_longest_path(nxt, visited | {nxt}, path + [nxt])
                if len(sub) > len(longest):
                    longest = sub
        return longest

    deepest_path: list[str] = []
    # Check ingress nodes first (gateways or edge nodes)
    ingress_nodes = [
        n.id
        for n in design.nodes
        if n.category.lower() in {"gateway", "cdn", "load_balancer"}
    ]
    if not ingress_nodes:
        ingress_nodes = list(node_map.keys())

    for root_id in ingress_nodes:
        candidate = dfs_longest_path(root_id, {root_id}, [root_id])
        if len(candidate) > len(deepest_path):
            deepest_path = candidate

    # Hops count is nodes in path - 1
    hops = len(deepest_path) - 1
    if hops > _MAX_SYNC_HOPS:
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.WARNING,
                message=(
                    f"Synchronous call chain depth ({hops} hops) exceeds recommended "
                    f"limit ({_MAX_SYNC_HOPS}). Path: {' -> '.join(deepest_path)}."
                ),
                node_ids=deepest_path,
                suggestion=(
                    "Decouple intermediate synchronous dependencies using "
                    "asynchronous message queues, event callbacks, or parallel "
                    "gateway aggregation."
                ),
            )
        )

    return issues
