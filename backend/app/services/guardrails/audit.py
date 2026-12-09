"""Structured guardrail audit logging and sensitive-data redaction."""

from __future__ import annotations

import json
import logging
import re
from collections import deque
from datetime import UTC, datetime
from typing import Any

from app.schemas.guardrails import GuardrailDecision

audit_logger = logging.getLogger("app.guardrails.audit")

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?"
            r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"\b(?:sk|rk|pk)-(?:proj-|live-|test-)?[A-Za-z0-9_-]{16,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (
        re.compile(r"\b(Bearer)\s+[A-Za-z0-9._\-+/=]{12,}", re.IGNORECASE),
        r"\1 [REDACTED_TOKEN]",
    ),
    (
        re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:\s/@]+:)([^@\s/]+)(@)"),
        r"\1[REDACTED_PASSWORD]\3",
    ),
    (
        re.compile(
            r"(?i)\b(api_key|apikey|secret|secret_key|password|passwd|access_token|"
            r"auth_token|llm_api_key|gcp_billing_api_key|database_url|redis_url)"
            r"\s*([:=])\s*(['\"]?)([^\s'\",;]{4,})\3"
        ),
        r"\1\2[REDACTED]",
    ),
]


def redact_sensitive_text(text: str) -> str:
    """Redact credentials, tokens, connection strings, and private keys from text."""
    if not text:
        return text
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def contains_secret_pattern(text: str) -> bool:
    """Return True if text contains a recognizable credential or secret pattern."""
    if not text:
        return False
    return any(pattern.search(text) for pattern, _ in _SECRET_PATTERNS)


class GuardrailAuditRecorder:
    """Emits structured, secret-redacted guardrail audit events."""

    def __init__(self, max_events: int = 500, enabled: bool = True) -> None:
        self.enabled = enabled
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)

    def record(self, decision: GuardrailDecision) -> dict[str, Any]:
        """Log and buffer a redacted audit record for a GuardrailDecision."""
        event: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "correlation_id": decision.correlation_id,
            "stage": decision.affected_stage.value,
            "category": decision.category.value,
            "reason_code": decision.reason_code,
            "severity": decision.severity.value,
            "action": decision.action.value,
            "allowed": decision.allowed,
            "latency_ms": round(decision.latency_ms, 3),
            "retry_count": decision.retry_count,
            "findings_count": len(decision.findings),
            "finding_codes": [f.reason_code for f in decision.findings],
            "user_safe_message": redact_sensitive_text(decision.user_safe_message),
        }
        if not self.enabled:
            return event

        self._events.append(event)
        log_level = (
            logging.WARNING
            if not decision.allowed or decision.findings
            else logging.INFO
        )
        audit_logger.log(log_level, "guardrail_decision %s", json.dumps(event))
        return event

    def recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return most recent buffered audit events (for diagnostics/tests)."""
        items = list(self._events)
        return items[-limit:]

    def clear(self) -> None:
        """Clear in-memory event buffer (useful for test isolation)."""
        self._events.clear()
