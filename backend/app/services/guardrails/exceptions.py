"""Guardrail-specific exception types for fail-closed workflow enforcement."""

from __future__ import annotations

from app.schemas.guardrails import GuardrailDecision


class GuardrailError(Exception):
    """Base exception for guardrail enforcement failures."""

    def __init__(self, decision: GuardrailDecision) -> None:
        self.decision = decision
        super().__init__(decision.user_safe_message)


class GuardrailBlockedError(GuardrailError):
    """Raised when a guardrail blocks a request, context, or output."""


class GuardrailRateLimitError(GuardrailError):
    """Raised when request rate or burst limits are exceeded."""


class GuardrailCapacityError(GuardrailError):
    """Raised when concurrent generation capacity or timeouts are exceeded."""


class GuardrailApprovalRequiredError(GuardrailError):
    """Raised when a write/destructive tool action requires explicit user approval."""
