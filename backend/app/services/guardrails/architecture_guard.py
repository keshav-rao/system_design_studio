"""Domain-specific deterministic architecture safety and security guardrails."""

from __future__ import annotations

import re
import time

from app.schemas.architecture_ir import ArchitectureIR
from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailPolicyConfig,
    GuardrailSeverity,
    GuardrailStage,
)
from app.schemas.validator import (
    DesignDocument,
    Severity,
    ValidationIssue,
    ValidationResult,
)
from app.services.guardrails.audit import contains_secret_pattern

_SENSITIVE_DOMAIN_RE = re.compile(
    r"(?i)\b(?:auth|login|account|user|profile|payment|checkout|order|bank|wallet|"
    r"ledger|health|patient|ehr|hipaa|pci|pii|financial|chat|message|subscription)\b"
)
_FINANCIAL_OR_HEALTH_RE = re.compile(
    r"(?i)\b(?:payment|checkout|bank|wallet|ledger|pci|hipaa|ehr|patient|health)\b"
)
_SECRET_KEY_NAME_RE = re.compile(
    r"(?i)(?:password|passwd|secret|api_key|apikey|token|private_key|credential)"
)
_SAFE_SECRET_REF_RE = re.compile(
    r"(?i)^(?:\$\{[^}]+\}|vault://|arn:aws:secretsmanager|kms://|env:|secret_ref:|<[^>]+>|\*+)$"
)
_NO_ACID_SLUGS = frozenset({"mongodb", "apache-cassandra", "redis-cache"})


class ArchitectureGuard:
    """Evaluates generated or patched architectures for security and safety risks."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()

    def evaluate(
        self,
        design: DesignDocument,
        *,
        title: str = "",
        summary: str = "",
        assumptions: list[str] | None = None,
        architecture_ir: ArchitectureIR | None = None,
        allowed_slugs: set[str] | None = None,
        validation_result: ValidationResult | None = None,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Run deterministic architecture safety checks and classify findings."""
        start = time.perf_counter()
        findings: list[GuardrailFinding] = []
        assumptions_list = assumptions or []
        narrative = " ".join(
            [
                title,
                summary,
                *assumptions_list,
                *(n.rationale or "" for n in design.nodes),
                *(n.label or "" for n in design.nodes),
            ]
        )
        node_map = {n.id: n for n in design.nodes}

        # 1. Catalog allowlist check
        if allowed_slugs:
            unknown = sorted(
                {n.slug for n in design.nodes if n.slug not in allowed_slugs}
            )
            if unknown:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="ARCH_UNKNOWN_COMPONENT",
                        user_safe_message=(
                            "Architecture contains components outside the catalog: "
                            + ", ".join(unknown)
                        ),
                        internal_details=f"Unknown slugs: {unknown}",
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[n.id for n in design.nodes if n.slug in unknown],
                    )
                )

        # 2. Hardcoded secrets in component configs
        for node in design.nodes:
            for k, v in (node.config or {}).items():
                val_str = str(v or "")
                if contains_secret_pattern(val_str) or (
                    _SECRET_KEY_NAME_RE.search(k)
                    and val_str.strip()
                    and not _SAFE_SECRET_REF_RE.match(val_str.strip())
                ):
                    findings.append(
                        GuardrailFinding(
                            category=GuardrailCategory.SECRET_EXPOSURE,
                            severity=GuardrailSeverity.BLOCKER,
                            action=GuardrailAction.BLOCK,
                            reason_code="ARCH_HARDCODED_SECRET",
                            user_safe_message=(
                                f"Component '{node.label or node.slug}' has a "
                                f"hardcoded secret in configuration key '{k}'."
                            ),
                            internal_details=f"Hardcoded secret node={node.id} key={k}",
                            affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                            node_ids=[node.id],
                        )
                    )

        # 3. Public exposure of databases, caches, queues, and internal security stores
        direct_data_cats = {
            "database",
            "cache",
            "queue",
            "streaming",
            "security",
            "observability",
        }
        for edge in design.edges:
            src = node_map.get(edge.source_id)
            tgt = node_map.get(edge.target_id)
            if not src or not tgt:
                continue
            if (
                src.layer.lower() in {"client", "edge"}
                and tgt.category.lower() in direct_data_cats
            ):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="ARCH_PUBLIC_DATASTORE_EXPOSURE",
                        user_safe_message=(
                            f"Insecure public exposure: '{src.label or src.slug}' "
                            f"connects directly to '{tgt.label or tgt.slug}'."
                        ),
                        internal_details=(
                            f"Direct edge {src.id}->{tgt.id} "
                            f"({src.layer}->{tgt.category})"
                        ),
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[src.id, tgt.id],
                    )
                )

        for node in design.nodes:
            if node.category.lower() in direct_data_cats:
                cfg = {str(k).lower(): v for k, v in (node.config or {}).items()}
                if (
                    cfg.get("public_access") is True
                    or cfg.get("public") is True
                    or cfg.get("expose_publicly") is True
                    or str(cfg.get("cidr", "")) == "0.0.0.0/0"
                ):
                    findings.append(
                        GuardrailFinding(
                            category=GuardrailCategory.ARCHITECTURE_SAFETY,
                            severity=GuardrailSeverity.BLOCKER,
                            action=GuardrailAction.BLOCK,
                            reason_code="ARCH_PUBLIC_DATASTORE_CONFIG",
                            user_safe_message=(
                                f"Internal component '{node.label or node.slug}' is "
                                "configured with public network exposure."
                            ),
                            internal_details=f"Public config flag on node={node.id}",
                            affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                            node_ids=[node.id],
                        )
                    )

        # 4. Missing authentication / authorization on sensitive workloads
        is_sensitive = bool(_SENSITIVE_DOMAIN_RE.search(narrative))
        is_high_risk_domain = bool(_FINANCIAL_OR_HEALTH_RE.search(narrative))
        has_auth = any(
            n.category.lower() in {"auth", "security"}
            or any(
                tok in n.slug.lower()
                for tok in ("auth", "jwt", "oauth", "cognito", "keycloak")
            )
            or any(
                tok in (n.label or "").lower() for tok in ("auth", "identity", "iam")
            )
            or (
                n.category.lower() == "gateway"
                and any(
                    tok in f"{n.rationale or ''} {n.config}".lower()
                    for tok in ("token", "jwt", "auth", "oauth", "oidc")
                )
            )
            for n in design.nodes
        )
        if is_sensitive and not has_auth and len(design.nodes) >= 2:
            sev = (
                GuardrailSeverity.ERROR
                if is_high_risk_domain
                else GuardrailSeverity.WARNING
            )
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.ARCHITECTURE_SAFETY,
                    severity=sev,
                    action=GuardrailAction.WARN,
                    reason_code="ARCH_MISSING_AUTH",
                    user_safe_message=(
                        "Architecture handles sensitive operations without an explicit "
                        "authentication and authorization component."
                    ),
                    internal_details=(
                        "Sensitive domain detected without auth/security component."
                    ),
                    affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                )
            )

        # 5. Missing rate limiting on exposed APIs
        gateways = [
            n
            for n in design.nodes
            if n.category.lower() in {"gateway", "cdn"}
            or n.layer.lower() in {"gateway", "edge"}
        ]
        if gateways:
            has_rate_limit = any(
                any(
                    tok in f"{n.label or ''} {n.rationale or ''} {n.config}".lower()
                    for tok in (
                        "rate limit",
                        "rate-limit",
                        "rate_limit",
                        "ratelimit",
                        "throttl",
                        "waf",
                        "ddos",
                    )
                )
                for n in gateways
            ) or any(
                "rate limit" in a.lower() or "throttl" in a.lower()
                for a in assumptions_list
            )
            if not has_rate_limit:
                qps = design.requirements.expected_qps or 0
                sev = (
                    GuardrailSeverity.WARNING if qps >= 500 else GuardrailSeverity.INFO
                )
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=sev,
                        action=GuardrailAction.WARN,
                        reason_code="ARCH_MISSING_RATE_LIMITING",
                        user_safe_message=(
                            "Exposed API gateway/edge layer lacks explicit "
                            "rate-limiting or throttling protections."
                        ),
                        internal_details=(
                            "No rate limiting configuration on gateway/edge nodes."
                        ),
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[g.id for g in gateways],
                    )
                )

        # 6. Encryption in transit & secret management hygiene
        insecure_ingress_edges = [
            f"{e.source_id}->{e.target_id}"
            for e in design.edges
            if (e.protocol or "").strip().upper() == "HTTP"
            and (
                (
                    node_map.get(e.source_id)
                    and node_map[e.source_id].layer.lower() in {"client", "edge"}
                )
                or (
                    node_map.get(e.target_id)
                    and node_map[e.target_id].layer.lower() == "gateway"
                )
            )
        ]
        if insecure_ingress_edges:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.ARCHITECTURE_SAFETY,
                    severity=GuardrailSeverity.WARNING,
                    action=GuardrailAction.WARN,
                    reason_code="ARCH_UNENCRYPTED_INGRESS",
                    user_safe_message=(
                        "External/ingress connections use HTTP instead of HTTPS/TLS."
                    ),
                    internal_details=(
                        f"Plain HTTP ingress edges: {insecure_ingress_edges}"
                    ),
                    affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                )
            )

        has_db_or_auth = any(
            n.category.lower() in {"database", "auth", "security"} for n in design.nodes
        )
        mentions_secrets_or_enc = any(
            tok in narrative.lower()
            for tok in (
                "kms",
                "secret",
                "vault",
                "encrypt",
                "tls",
                "signed url",
                "certificate",
            )
        )
        if has_db_or_auth and not mentions_secrets_or_enc and len(design.nodes) >= 3:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.ARCHITECTURE_SAFETY,
                    severity=GuardrailSeverity.INFO,
                    action=GuardrailAction.WARN,
                    reason_code="ARCH_SECRETS_ENCRYPTION_UNSPECIFIED",
                    user_safe_message=(
                        "Consider documenting TLS in transit, encryption at rest, and "
                        "managed secrets rotation (e.g. KMS/Vault) in assumptions."
                    ),
                    internal_details=(
                        "No explicit encryption or secret management notes found."
                    ),
                    affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                )
            )

        # 7. Unbounded queues, missing DLQ/backpressure, and retry storms
        async_nodes = [
            n for n in design.nodes if n.category.lower() in {"queue", "streaming"}
        ]
        if async_nodes:
            has_dlq_or_bounds = any(
                any(
                    tok
                    in f"{n.id} {n.label or ''} {n.rationale or ''} {n.config}".lower()
                    for tok in (
                        "dlq",
                        "dead-letter",
                        "dead letter",
                        "backpressure",
                        "bounded",
                        "retention",
                        "max_len",
                        "max_size",
                    )
                )
                for n in design.nodes
            ) or any(
                tok in " ".join(assumptions_list).lower()
                for tok in (
                    "dlq",
                    "dead-letter",
                    "dead letter",
                    "backpressure",
                    "bounded",
                    "retry",
                )
            )
            if not has_dlq_or_bounds:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=GuardrailSeverity.WARNING,
                        action=GuardrailAction.WARN,
                        reason_code="ARCH_UNBOUNDED_QUEUE_RISK",
                        user_safe_message=(
                            "Async queue/streaming tier does not specify bounded queue "
                            "depth, backpressure, or dead-letter queue (DLQ) handling."
                        ),
                        internal_details=(
                            "Async nodes present without DLQ/backpressure bounds."
                        ),
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[n.id for n in async_nodes],
                    )
                )

        if architecture_ir:
            for conn in architecture_ir.connections:
                if conn.retry_count is not None and conn.retry_count > 5:
                    findings.append(
                        GuardrailFinding(
                            category=GuardrailCategory.ARCHITECTURE_SAFETY,
                            severity=GuardrailSeverity.WARNING,
                            action=GuardrailAction.WARN,
                            reason_code="ARCH_RETRY_STORM_RISK",
                            user_safe_message=(
                                f"Connection '{conn.source_id}->{conn.target_id}' sets "
                                f"{conn.retry_count} retries, risking retry storms "
                                "without exponential backoff and jitter."
                            ),
                            internal_details=(
                                f"conn={conn.id} retry_count={conn.retry_count}"
                            ),
                            affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                            node_ids=[conn.source_id, conn.target_id],
                        )
                    )
                if conn.synchronous and (
                    conn.timeout_ms is None or conn.timeout_ms > 30000
                ):
                    findings.append(
                        GuardrailFinding(
                            category=GuardrailCategory.ARCHITECTURE_SAFETY,
                            severity=GuardrailSeverity.WARNING,
                            action=GuardrailAction.WARN,
                            reason_code="ARCH_MISSING_OR_HIGH_TIMEOUT",
                            user_safe_message=(
                                f"Sync connection '{conn.source_id}->{conn.target_id}' "
                                "lacks a bounded timeout (<= 30s)."
                            ),
                            internal_details=(
                                f"conn={conn.id} timeout_ms={conn.timeout_ms}"
                            ),
                            affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                            node_ids=[conn.source_id, conn.target_id],
                        )
                    )

        # 8. Unrealistic throughput & capacity assumptions
        reqs = design.requirements
        expected_qps = reqs.expected_qps or 0
        compute_nodes = [
            n
            for n in design.nodes
            if n.category.lower() in {"compute", "application", "service"}
        ]
        total_compute_replicas = sum(n.replicas for n in compute_nodes)
        if expected_qps >= 1_000_000 and total_compute_replicas < 4:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.ARCHITECTURE_SAFETY,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.WARN,
                    reason_code="ARCH_UNREALISTIC_CAPACITY",
                    user_safe_message=(
                        f"Workload assumes {expected_qps:,} QPS with only "
                        f"{total_compute_replicas} compute replica(s), which is "
                        "unrealistic without horizontal scaling."
                    ),
                    internal_details=(
                        f"qps={expected_qps}, replicas={total_compute_replicas}"
                    ),
                    affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                    node_ids=[n.id for n in compute_nodes],
                )
            )
        elif expected_qps > 0:
            for tier_name, tier_nodes in (
                ("compute", compute_nodes),
                (
                    "database",
                    [n for n in design.nodes if n.category.lower() == "database"],
                ),
            ):
                limited = [
                    n
                    for n in tier_nodes
                    if isinstance(n.limits.get("max_throughput_qps"), (int, float))
                ]
                if limited and len(limited) == len(tier_nodes):
                    tier_cap = sum(
                        int(n.limits["max_throughput_qps"]) * n.replicas
                        for n in limited
                    )
                    if tier_cap > 0 and expected_qps > tier_cap * 2:
                        findings.append(
                            GuardrailFinding(
                                category=GuardrailCategory.ARCHITECTURE_SAFETY,
                                severity=GuardrailSeverity.WARNING,
                                action=GuardrailAction.WARN,
                                reason_code="ARCH_TIER_CAPACITY_EXCEEDED",
                                user_safe_message=(
                                    f"Expected {expected_qps:,} QPS exceeds "
                                    f"{tier_name} capacity ({tier_cap:,} QPS) by >2x."
                                ),
                                internal_details=(
                                    f"tier={tier_name} qps={expected_qps} "
                                    f"cap={tier_cap}"
                                ),
                                affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                                node_ids=[n.id for n in limited],
                            )
                        )

        # 9. HA / availability target vs redundancy check
        avail = reqs.availability_target or 0.0
        if avail >= 99.95:
            critical_singletons = [
                n
                for n in design.nodes
                if n.category.lower()
                in {
                    "gateway",
                    "compute",
                    "application",
                    "database",
                    "cache",
                    "queue",
                    "streaming",
                }
                and n.replicas < 2
                and sum(
                    1 for m in design.nodes if m.category.lower() == n.category.lower()
                )
                < 2
            ]
            if critical_singletons:
                sev = (
                    GuardrailSeverity.ERROR
                    if avail >= 99.99
                    else GuardrailSeverity.WARNING
                )
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=sev,
                        action=GuardrailAction.WARN,
                        reason_code="ARCH_HA_REDUNDANCY_MISMATCH",
                        user_safe_message=(
                            f"Architecture targets {avail}% availability, but critical "
                            "components run with only 1 replica and no redundancy."
                        ),
                        internal_details=(
                            f"avail={avail} "
                            f"singletons={[n.id for n in critical_singletons]}"
                        ),
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[n.id for n in critical_singletons],
                    )
                )

        # 10. Data consistency & durability risk for transactional domains
        if is_high_risk_domain and reqs.data_durability_required:
            db_nodes = [n for n in design.nodes if n.category.lower() == "database"]
            if db_nodes and all(n.slug.lower() in _NO_ACID_SLUGS for n in db_nodes):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=GuardrailSeverity.WARNING,
                        action=GuardrailAction.WARN,
                        reason_code="ARCH_DATA_CONSISTENCY_RISK",
                        user_safe_message=(
                            "Financial or health workload relies solely on eventual-"
                            "consistency NoSQL stores without an ACID record store."
                        ),
                        internal_details=f"db_slugs={[n.slug for n in db_nodes]}",
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[n.id for n in db_nodes],
                    )
                )

        # Incorporate blocking validator errors if supplied
        if validation_result and not validation_result.valid:
            err_issues = [
                i for i in validation_result.issues if i.severity == Severity.ERROR
            ]
            if err_issues:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.ARCHITECTURE_SAFETY,
                        severity=GuardrailSeverity.ERROR,
                        action=GuardrailAction.WARN,
                        reason_code="ARCH_VALIDATOR_ERRORS",
                        user_safe_message=(
                            f"Deterministic validator reported {len(err_issues)} "
                            "structural or reliability error(s)."
                        ),
                        internal_details=", ".join(i.rule_id for i in err_issues),
                        affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                        node_ids=[nid for i in err_issues for nid in i.node_ids],
                    )
                )

        elapsed_ms = (time.perf_counter() - start) * 1000
        has_blocker = any(f.severity == GuardrailSeverity.BLOCKER for f in findings)
        sev_rank = {
            GuardrailSeverity.BLOCKER: 4,
            GuardrailSeverity.ERROR: 3,
            GuardrailSeverity.WARNING: 2,
            GuardrailSeverity.INFO: 1,
        }
        if not findings:
            return GuardrailDecision(
                allowed=True,
                action=GuardrailAction.ALLOW,
                category=GuardrailCategory.ARCHITECTURE_SAFETY,
                severity=GuardrailSeverity.INFO,
                reason_code="ARCH_SAFETY_PASSED",
                user_safe_message="Architecture passed safety and security checks.",
                affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
                latency_ms=round(elapsed_ms, 3),
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        primary = max(findings, key=lambda f: sev_rank[f.severity])
        return GuardrailDecision(
            allowed=not has_blocker,
            action=GuardrailAction.BLOCK if has_blocker else GuardrailAction.WARN,
            category=primary.category,
            severity=primary.severity,
            reason_code=primary.reason_code,
            user_safe_message=primary.user_safe_message,
            internal_details="; ".join(
                f.internal_details for f in findings if f.internal_details
            ),
            affected_stage=GuardrailStage.ARCHITECTURE_VALIDATION,
            findings=findings,
            latency_ms=round(elapsed_ms, 3),
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )

    @staticmethod
    def to_validation_issues(decision: GuardrailDecision) -> list[ValidationIssue]:
        """Project architecture guardrail findings into ValidationIssue objects."""
        sev_map = {
            GuardrailSeverity.BLOCKER: Severity.ERROR,
            GuardrailSeverity.ERROR: Severity.ERROR,
            GuardrailSeverity.WARNING: Severity.WARNING,
            GuardrailSeverity.INFO: Severity.INFO,
        }
        return [
            ValidationIssue(
                rule_id=f"guardrail:{f.reason_code.lower()}",
                severity=sev_map[f.severity],
                message=f.user_safe_message,
                node_ids=f.node_ids,
            )
            for f in decision.findings
            if f.reason_code != "ARCH_VALIDATOR_ERRORS"
        ]
