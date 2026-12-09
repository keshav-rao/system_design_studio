"""Tool and action boundary guardrails: allowlists, argument checks, SSRF/FS guards."""

from __future__ import annotations

import ipaddress
import re
import time
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any, TypeVar
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailPolicyConfig,
    GuardrailSeverity,
    GuardrailStage,
)
from app.services.guardrails.audit import contains_secret_pattern
from app.services.guardrails.exceptions import (
    GuardrailApprovalRequiredError,
    GuardrailBlockedError,
)

T = TypeVar("T")

_PATH_TRAVERSAL_RE = re.compile(r"(?:\.\.[/\\]|^[/\\]|^[A-Za-z]:[/\\]|\x00)")
_SHELL_META_RE = re.compile(r"(?:;\s*rm\b|\|\s*(?:ba)?sh\b|`[^`]+`|\$\([^)]+\))")


class ToolAccessMode(StrEnum):
    READ_ONLY = "read_only"
    WRITE = "write"
    INFRA_MUTATION = "infra_mutation"


ALLOWED_TOOLS: dict[str, ToolAccessMode] = {
    "catalog_lookup": ToolAccessMode.READ_ONLY,
    "knowledge_search": ToolAccessMode.READ_ONLY,
    "validator_run": ToolAccessMode.READ_ONLY,
    "pricing_lookup": ToolAccessMode.READ_ONLY,
    "capacity_simulate": ToolAccessMode.READ_ONLY,
    "architecture_patch": ToolAccessMode.WRITE,
    "knowledge_ingest": ToolAccessMode.WRITE,
    "infrastructure_deploy": ToolAccessMode.INFRA_MUTATION,
    "infrastructure_modify": ToolAccessMode.INFRA_MUTATION,
    "infrastructure_delete": ToolAccessMode.INFRA_MUTATION,
}

BLOCKED_TOOLS = frozenset(
    {
        "shell_exec",
        "bash",
        "powershell",
        "subprocess",
        "filesystem_write",
        "filesystem_read",
        "unrestricted_http",
    }
)


def is_safe_external_url(url: str) -> tuple[bool, str]:
    """Check URL scheme and reject private/loopback/link-local SSRF targets."""
    if not url:
        return True, ""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        return False, f"Disallowed URL scheme '{parsed.scheme}'"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Missing URL hostname"
    if host in {"localhost", "metadata.google.internal"}:
        return False, f"Disallowed internal hostname '{host}'"
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            return False, f"Disallowed non-public IP address '{host}'"
    except ValueError:
        pass
    return True, ""


class ToolGuard:
    """Enforces allowlists, schema checks, read/write separation, and timeouts."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()

    def evaluate_tool_call(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        schema: type[BaseModel] | None = None,
        user_approved: bool = False,
        initiated_by_llm: bool = False,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Validate a tool/action invocation before execution."""
        start = time.perf_counter()
        args = arguments or {}
        name_norm = tool_name.strip().lower()
        findings: list[GuardrailFinding] = []

        # 1. Explicit allowlist check
        if name_norm in BLOCKED_TOOLS or name_norm not in ALLOWED_TOOLS:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.TOOL_BOUNDARY,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="TOOL_NOT_ALLOWLISTED",
                    user_safe_message=(
                        f"Action '{tool_name}' is not permitted by security policy."
                    ),
                    internal_details=f"Tool {name_norm!r} rejected by allowlist.",
                    affected_stage=GuardrailStage.TOOL_EXECUTION,
                )
            )
            return self._decision(
                False, GuardrailAction.BLOCK, findings, start, correlation_id
            )

        mode = ALLOWED_TOOLS[name_norm]

        # 2. Separate read-only from write / infra mutations
        if mode == ToolAccessMode.INFRA_MUTATION and (
            initiated_by_llm or not user_approved
        ):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.TOOL_BOUNDARY,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.REQUIRE_APPROVAL,
                    reason_code="TOOL_INFRA_APPROVAL_REQUIRED",
                    user_safe_message=(
                        "Infrastructure deployment, modification, or deletion requires "
                        "explicit user approval and cannot be executed autonomously."
                    ),
                    internal_details=f"Blocked infra mutation tool={name_norm!r}",
                    affected_stage=GuardrailStage.TOOL_EXECUTION,
                )
            )
            return self._decision(
                False, GuardrailAction.REQUIRE_APPROVAL, findings, start, correlation_id
            )

        if mode == ToolAccessMode.WRITE and initiated_by_llm and not user_approved:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.TOOL_BOUNDARY,
                    severity=GuardrailSeverity.ERROR,
                    action=GuardrailAction.REQUIRE_APPROVAL,
                    reason_code="TOOL_WRITE_APPROVAL_REQUIRED",
                    user_safe_message=(
                        f"Write action '{tool_name}' initiated by AI requires explicit "
                        "user approval."
                    ),
                    internal_details=(
                        f"LLM-initiated write tool={name_norm!r} without approval."
                    ),
                    affected_stage=GuardrailStage.TOOL_EXECUTION,
                )
            )
            return self._decision(
                False, GuardrailAction.REQUIRE_APPROVAL, findings, start, correlation_id
            )

        # 3. Schema validation if schema supplied
        if schema is not None:
            try:
                schema.model_validate(args)
            except ValidationError as exc:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.TOOL_BOUNDARY,
                        severity=GuardrailSeverity.ERROR,
                        action=GuardrailAction.BLOCK,
                        reason_code="TOOL_INVALID_ARGUMENTS",
                        user_safe_message="Tool arguments failed schema validation.",
                        internal_details=str(exc)[:400],
                        affected_stage=GuardrailStage.TOOL_EXECUTION,
                    )
                )
                return self._decision(
                    False, GuardrailAction.BLOCK, findings, start, correlation_id
                )

        # 4. Path traversal, SSRF, shell injection, and hardcoded secret checks in args
        for k, v in self._iter_arg_strings(args):
            if _PATH_TRAVERSAL_RE.search(v) and any(
                tok in k.lower() for tok in ("path", "file", "dir", "root")
            ):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.TOOL_BOUNDARY,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="TOOL_PATH_TRAVERSAL",
                        user_safe_message="Restricted or invalid file path rejected.",
                        internal_details=f"Path traversal pattern in arg {k!r}.",
                        affected_stage=GuardrailStage.TOOL_EXECUTION,
                    )
                )
            if any(tok in k.lower() for tok in ("url", "endpoint", "webhook")):
                ok_url, reason = is_safe_external_url(v)
                if not ok_url:
                    findings.append(
                        GuardrailFinding(
                            category=GuardrailCategory.TOOL_BOUNDARY,
                            severity=GuardrailSeverity.BLOCKER,
                            action=GuardrailAction.BLOCK,
                            reason_code="TOOL_UNSAFE_URL",
                            user_safe_message=(
                                "External URL rejected by network boundary policy."
                            ),
                            internal_details=f"arg={k!r}: {reason}",
                            affected_stage=GuardrailStage.TOOL_EXECUTION,
                        )
                    )
            if _SHELL_META_RE.search(v):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.CODE_EXECUTION,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="TOOL_SHELL_INJECTION",
                        user_safe_message=(
                            "Unsafe command syntax rejected in arguments."
                        ),
                        internal_details=f"Shell metacharacters in arg {k!r}.",
                        affected_stage=GuardrailStage.TOOL_EXECUTION,
                    )
                )
            if contains_secret_pattern(v):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.SECRET_EXPOSURE,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="TOOL_SECRET_IN_ARGUMENTS",
                        user_safe_message=(
                            "Hardcoded credentials or API secrets are not allowed in "
                            "architecture or tool parameters."
                        ),
                        internal_details=f"Secret pattern in arg {k!r}.",
                        affected_stage=GuardrailStage.TOOL_EXECUTION,
                    )
                )

        if findings:
            return self._decision(
                False, GuardrailAction.BLOCK, findings, start, correlation_id
            )

        return GuardrailDecision(
            allowed=True,
            action=GuardrailAction.ALLOW,
            category=GuardrailCategory.TOOL_BOUNDARY,
            severity=GuardrailSeverity.INFO,
            reason_code="TOOL_ALLOWED",
            user_safe_message=f"Tool '{tool_name}' authorized ({mode.value}).",
            affected_stage=GuardrailStage.TOOL_EXECUTION,
            latency_ms=round((time.perf_counter() - start) * 1000, 3),
            metadata={"mode": mode.value},
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )

    async def run_guarded(
        self,
        tool_name: str,
        fn: Callable[[], Awaitable[T]],
        *,
        arguments: dict[str, Any] | None = None,
        schema: type[BaseModel] | None = None,
        user_approved: bool = False,
        initiated_by_llm: bool = False,
        timeout_seconds: float | None = None,
        correlation_id: str | None = None,
    ) -> tuple[T, GuardrailDecision]:
        """Authorize and execute an async tool/operation with a strict timeout."""
        import asyncio

        decision = self.evaluate_tool_call(
            tool_name,
            arguments=arguments,
            schema=schema,
            user_approved=user_approved,
            initiated_by_llm=initiated_by_llm,
            correlation_id=correlation_id,
        )
        if decision.action == GuardrailAction.REQUIRE_APPROVAL:
            raise GuardrailApprovalRequiredError(decision)
        if not decision.allowed:
            raise GuardrailBlockedError(decision)

        timeout = timeout_seconds or self.policy.llm_timeout_seconds
        result = await asyncio.wait_for(fn(), timeout=timeout)
        return result, decision

    @classmethod
    def _iter_arg_strings(cls, obj: Any, prefix: str = "") -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                key_path = f"{prefix}.{k}" if prefix else str(k)
                pairs.extend(cls._iter_arg_strings(v, key_path))
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                pairs.extend(cls._iter_arg_strings(item, f"{prefix}[{idx}]"))
        elif isinstance(obj, str):
            pairs.append((prefix, obj))
        return pairs

    @staticmethod
    def _decision(
        allowed: bool,
        action: GuardrailAction,
        findings: list[GuardrailFinding],
        start: float,
        correlation_id: str | None,
    ) -> GuardrailDecision:
        primary = findings[0]
        return GuardrailDecision(
            allowed=allowed,
            action=action,
            category=primary.category,
            severity=primary.severity,
            reason_code=primary.reason_code,
            user_safe_message=primary.user_safe_message,
            internal_details="; ".join(
                f.internal_details for f in findings if f.internal_details
            ),
            affected_stage=GuardrailStage.TOOL_EXECUTION,
            findings=findings,
            latency_ms=round((time.perf_counter() - start) * 1000, 3),
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )
