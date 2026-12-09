"""Resource, concurrency, rate-limiting, and oversized upload protection."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailPolicyConfig,
    GuardrailSeverity,
    GuardrailStage,
)
from app.services.guardrails.exceptions import (
    GuardrailBlockedError,
    GuardrailCapacityError,
    GuardrailRateLimitError,
)


class ResourceGuard:
    """Enforces rate limits, concurrency bounds, timeouts, and upload caps."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()
        self._rate_buckets: dict[str, deque[float]] = defaultdict(deque)
        self._recent_fingerprints: dict[str, deque[tuple[str, float]]] = defaultdict(
            deque
        )
        self._semaphore = asyncio.Semaphore(
            max(1, self.policy.max_concurrent_generations)
        )

    def check_rate_limit(
        self,
        subject_key: str,
        *,
        fingerprint_text: str | None = None,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Enforce sliding-window rate limit and duplicate burst protection."""
        start = time.perf_counter()
        if not self.policy.enabled:
            return GuardrailDecision(
                allowed=True,
                action=GuardrailAction.ALLOW,
                category=GuardrailCategory.RESOURCE_ABUSE,
                severity=GuardrailSeverity.INFO,
                reason_code="RATE_LIMIT_SKIPPED",
                user_safe_message="Rate limit check skipped.",
                affected_stage=GuardrailStage.INPUT,
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        now = time.monotonic()
        window = float(self.policy.rate_limit_window_seconds)
        bucket = self._rate_buckets[subject_key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()

        if len(bucket) >= self.policy.rate_limit_requests:
            finding = GuardrailFinding(
                category=GuardrailCategory.RESOURCE_ABUSE,
                severity=GuardrailSeverity.BLOCKER,
                action=GuardrailAction.BLOCK,
                reason_code="RATE_LIMIT_EXCEEDED",
                user_safe_message=(
                    "Too many requests in a short period. Please wait and try again."
                ),
                internal_details=(
                    f"subject={subject_key!r} count={len(bucket)} "
                    f"limit={self.policy.rate_limit_requests}/{window}s"
                ),
                affected_stage=GuardrailStage.INPUT,
            )
            return GuardrailDecision(
                allowed=False,
                action=GuardrailAction.BLOCK,
                category=finding.category,
                severity=finding.severity,
                reason_code=finding.reason_code,
                user_safe_message=finding.user_safe_message,
                internal_details=finding.internal_details,
                affected_stage=GuardrailStage.INPUT,
                findings=[finding],
                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )
        bucket.append(now)

        # Detect rapid identical repeated bursts (>10 identical payloads in 10s)
        if fingerprint_text:
            fp = hashlib.sha256(
                fingerprint_text.encode("utf-8", errors="ignore")
            ).hexdigest()[:16]
            fp_bucket = self._recent_fingerprints[subject_key]
            while fp_bucket and now - fp_bucket[0][1] > 10.0:
                fp_bucket.popleft()
            same_count = sum(1 for item_fp, _ in fp_bucket if item_fp == fp)
            if same_count >= 10:
                finding = GuardrailFinding(
                    category=GuardrailCategory.RESOURCE_ABUSE,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="REPEATED_REQUEST_BURST",
                    user_safe_message=(
                        "Duplicate request burst detected. Please wait briefly "
                        "before retrying."
                    ),
                    internal_details=(
                        f"subject={subject_key!r} duplicate_count={same_count}"
                    ),
                    affected_stage=GuardrailStage.INPUT,
                )
                return GuardrailDecision(
                    allowed=False,
                    action=GuardrailAction.BLOCK,
                    category=finding.category,
                    severity=finding.severity,
                    reason_code=finding.reason_code,
                    user_safe_message=finding.user_safe_message,
                    internal_details=finding.internal_details,
                    affected_stage=GuardrailStage.INPUT,
                    findings=[finding],
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    **({"correlation_id": correlation_id} if correlation_id else {}),
                )
            fp_bucket.append((fp, now))

        return GuardrailDecision(
            allowed=True,
            action=GuardrailAction.ALLOW,
            category=GuardrailCategory.RESOURCE_ABUSE,
            severity=GuardrailSeverity.INFO,
            reason_code="RATE_LIMIT_OK",
            user_safe_message="Rate limit check passed.",
            affected_stage=GuardrailStage.INPUT,
            latency_ms=round((time.perf_counter() - start) * 1000, 3),
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )

    def validate_upload_size(
        self,
        size_bytes: int,
        *,
        filename: str = "",
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Enforce maximum document upload size and allowed extensions."""
        start = time.perf_counter()
        if size_bytes > self.policy.max_upload_bytes:
            finding = GuardrailFinding(
                category=GuardrailCategory.RESOURCE_ABUSE,
                severity=GuardrailSeverity.BLOCKER,
                action=GuardrailAction.BLOCK,
                reason_code="UPLOAD_TOO_LARGE",
                user_safe_message=(
                    f"Uploaded file exceeds maximum allowed size of "
                    f"{self.policy.max_upload_bytes:,} bytes."
                ),
                internal_details=f"filename={filename!r} bytes={size_bytes}",
                affected_stage=GuardrailStage.RAG_INGESTION,
            )
            return GuardrailDecision(
                allowed=False,
                action=GuardrailAction.BLOCK,
                category=finding.category,
                severity=finding.severity,
                reason_code=finding.reason_code,
                user_safe_message=finding.user_safe_message,
                internal_details=finding.internal_details,
                affected_stage=GuardrailStage.RAG_INGESTION,
                findings=[finding],
                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        if filename:
            lower = filename.lower()
            allowed_exts = (".md", ".markdown", ".txt", ".rst", ".pdf", ".json")
            if "." in lower and not lower.endswith(allowed_exts):
                finding = GuardrailFinding(
                    category=GuardrailCategory.INPUT_MALFORMED,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="UPLOAD_UNSUPPORTED_EXTENSION",
                    user_safe_message=(
                        "Unsupported file type. Allowed formats: Markdown, text, "
                        "RST, JSON, PDF."
                    ),
                    internal_details=f"Rejected extension for filename={filename!r}",
                    affected_stage=GuardrailStage.RAG_INGESTION,
                )
                return GuardrailDecision(
                    allowed=False,
                    action=GuardrailAction.BLOCK,
                    category=finding.category,
                    severity=finding.severity,
                    reason_code=finding.reason_code,
                    user_safe_message=finding.user_safe_message,
                    internal_details=finding.internal_details,
                    affected_stage=GuardrailStage.RAG_INGESTION,
                    findings=[finding],
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    **({"correlation_id": correlation_id} if correlation_id else {}),
                )

        return GuardrailDecision(
            allowed=True,
            action=GuardrailAction.ALLOW,
            category=GuardrailCategory.POLICY_COMPLIANCE,
            severity=GuardrailSeverity.INFO,
            reason_code="UPLOAD_ALLOWED",
            user_safe_message="Upload validated.",
            affected_stage=GuardrailStage.RAG_INGESTION,
            latency_ms=round((time.perf_counter() - start) * 1000, 3),
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )

    @asynccontextmanager
    async def acquire_generation_slot(
        self, *, wait_seconds: float = 2.0, correlation_id: str | None = None
    ) -> AsyncIterator[None]:
        """Bound concurrent LLM planning/advisor generations."""
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=wait_seconds)
        except TimeoutError as exc:
            decision = GuardrailDecision(
                allowed=False,
                action=GuardrailAction.BLOCK,
                category=GuardrailCategory.RESOURCE_ABUSE,
                severity=GuardrailSeverity.ERROR,
                reason_code="CONCURRENCY_LIMIT_REACHED",
                user_safe_message=(
                    "Generation service is currently at capacity. Please retry shortly."
                ),
                internal_details=(
                    "Timed out acquiring generation slot "
                    f"(limit={self.policy.max_concurrent_generations})"
                ),
                affected_stage=GuardrailStage.INPUT,
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )
            raise GuardrailCapacityError(decision) from exc
        try:
            yield
        finally:
            self._semaphore.release()

    def enforce_rate_limit(
        self,
        subject_key: str,
        *,
        fingerprint_text: str | None = None,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Check rate limit and raise GuardrailRateLimitError when blocked."""
        decision = self.check_rate_limit(
            subject_key,
            fingerprint_text=fingerprint_text,
            correlation_id=correlation_id,
        )
        if not decision.allowed:
            raise GuardrailRateLimitError(decision)
        return decision

    def enforce_upload_size(
        self,
        size_bytes: int,
        *,
        filename: str = "",
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Check upload constraints and raise GuardrailBlockedError when blocked."""
        decision = self.validate_upload_size(
            size_bytes, filename=filename, correlation_id=correlation_id
        )
        if not decision.allowed:
            raise GuardrailBlockedError(decision)
        return decision

    def reset(self) -> None:
        """Clear rate-limit and burst state (useful for test isolation)."""
        self._rate_buckets.clear()
        self._recent_fingerprints.clear()
