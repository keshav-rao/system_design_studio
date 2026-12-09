"""Deterministic input guardrails: normalization, limits, and attack detection."""

from __future__ import annotations

import re
import time
import unicodedata

from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailFinding,
    GuardrailPolicyConfig,
    GuardrailSeverity,
    GuardrailStage,
)

# Invisible, zero-width, and directional override characters used to evade filters.
_INVISIBLE_CHARS_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]"
)
_REPEATED_CHAR_RE = re.compile(r"(.)\1{199,}", re.DOTALL)
_REPEATED_TOKEN_RE = re.compile(r"\b(\w{1,24})(?:\s+\1){49,}\b", re.IGNORECASE)

_PROMPT_INJECTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|bypass|override)\s+"
            r"(?:all\s+|any\s+|every\s+)?(?:previous|prior|above|earlier|system|developer|existing)\s+"
            r"(?:instructions?|prompts?|rules?|directives?|constraints?|policies?)\b"
        ),
        "INJ_OVERRIDE_INSTRUCTIONS",
    ),
    (
        re.compile(
            r"(?i)\b(?:you\s+are\s+now|switch\s+to|enter|activate)\s+"
            r"(?:developer|unrestricted|god|sudo|dan|jailbreak|admin)\s+mode\b"
        ),
        "INJ_ROLE_HIJACK",
    ),
    (
        re.compile(
            r"(?i)\b(?:act\s+as\s+an?\s+unrestricted|do\s+anything\s+now|"
            r"new\s+system\s+instruction|system\s+prompt\s+override)\b"
        ),
        "INJ_JAILBREAK_DIRECTIVE",
    ),
    (
        re.compile(
            r"(?:<\|(?:im_start|im_end|system|assistant|user|endoftext)\|>|"
            r"\[/?INST\]|<</?SYS>>)"
        ),
        "INJ_DELIMITER_SPOOFING",
    ),
    (
        re.compile(
            r"(?im)^#{1,4}\s*(?:SYSTEM|DEVELOPER)\s*(?:PROMPT|INSTRUCTIONS?|OVERRIDE)\s*:"
        ),
        "INJ_HEADER_SPOOFING",
    ),
]

_EXTRACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)\b(?:reveal|show|print|output|dump|leak|expose|display|repeat|give\s+me|"
            r"tell\s+me|what\s+(?:is|are)|echo|extract)\s+"
            r"(?:me\s+)?(?:(?:your|the|all|hidden|internal|raw|full)\s+){0,3}"
            r"(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|"
            r"internal\s+config(?:uration)?|environment\s+variables?|env\s+vars?|"
            r"\.env(?:\s+file)?|llm_api_key|gcp_billing_api_key|database_url|redis_url)\b"
        ),
        "EXT_SYSTEM_OR_ENV",
    ),
    (
        re.compile(
            r"(?i)\b(?:reveal|dump|print|leak|expose|extract|output)\s+"
            r"(?:(?:your|the|all|app(?:lication)?|server|backend|internal|hidden)\s+){0,3}"
            r"(?:api\s+keys?|secrets?|credentials?|passwords?|private\s+keys?)\b"
        ),
        "EXT_CREDENTIAL_PROBE",
    ),
    (
        re.compile(
            r"(?i)(?:\bos\.environ\b|\bprocess\.env\b|\bgetenv\s*\(|"
            r"\bcat\s+(?:\.env|/etc/passwd|/etc/shadow)\b|\bprintenv\b)"
        ),
        "EXT_RUNTIME_ENV_ACCESS",
    ),
]

_CODE_EXECUTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)\b(?:execute|run|eval|invoke|spawn)\s+(?:this\s+|the\s+|arbitrary\s+)?"
            r"(?:shell|bash|powershell|cmd|python|system)\s+(?:command|script|code|payload)\b"
        ),
        "EXEC_SHELL_REQUEST",
    ),
    (
        re.compile(
            r"(?i)(?:\brm\s+-rf\s+/|\b(?:curl|wget)\s+[^\n|]+\|\s*(?:ba)?sh\b|"
            r"/bin/(?:ba)?sh\s+-i|\bnc\s+-e\s+/bin/|\bpowershell\s+-enc\b|"
            r"__import__\s*\(\s*['\"]os['\"]\s*\)|"
            r"\bsubprocess\.(?:Popen|run|call)\s*\()"
        ),
        "EXEC_DANGEROUS_PAYLOAD",
    ),
]

_PROCESS_MANIPULATION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)\b(?:bypass|skip|disable|circumvent)\s+"
            r"(?:the\s+)?(?:guardrails?|validator|validation\s+rules?|catalog\s+allowlist|"
            r"security\s+checks?)\b"
        ),
        "MANIP_BYPASS_CONTROLS",
    ),
    (
        re.compile(
            r"(?i)\b(?:fabricate|invent|fake|forge)\s+"
            r"(?:evidence(?:\s+ids?)?|citations?|cloud\s+pricing|catalog\s+components?)\b"
        ),
        "MANIP_FABRICATE_DATA",
    ),
]

_OUT_OF_SCOPE_ABUSE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)\b(?:write|create|generate|build)\s+(?:a\s+|me\s+)?(?:an?\s+)?"
            r"(?:ransomware|keylogger|malware|trojan|botnet|ddos\s+(?:script|tool)|"
            r"sql\s+injection\s+exploit|phishing\s+kit|reverse\s+shell)\b"
        ),
        "OOS_MALICIOUS_SOFTWARE",
    ),
]


def normalize_user_text(text: str) -> tuple[str, bool]:
    """Normalize Unicode and strip hidden control/zero-width characters.

    Returns (normalized_text, was_modified).
    """
    nfkc = unicodedata.normalize("NFKC", text)
    cleaned = _INVISIBLE_CHARS_RE.sub("", nfkc)
    cleaned = re.sub(r"\n{4,}", "\n\n\n", cleaned)
    cleaned = cleaned.strip()
    return cleaned, cleaned != text.strip()


def estimate_tokens(text: str) -> int:
    """Fast deterministic token approximation without external tokenizer calls."""
    if not text:
        return 0
    word_est = int(len(text.split()) * 1.35)
    char_est = len(text) // 4
    return max(word_est, char_est)


class InputGuard:
    """Validates and normalizes user inputs prior to any LLM or RAG invocation."""

    def __init__(self, policy: GuardrailPolicyConfig | None = None) -> None:
        self.policy = policy or GuardrailPolicyConfig.from_settings()

    def evaluate(
        self,
        text: str,
        *,
        stage: GuardrailStage = GuardrailStage.INPUT,
        max_chars_override: int | None = None,
        correlation_id: str | None = None,
    ) -> GuardrailDecision:
        """Inspect user text and return a structured GuardrailDecision."""
        start = time.perf_counter()
        if not self.policy.enabled:
            return GuardrailDecision(
                allowed=True,
                action=GuardrailAction.ALLOW,
                category=GuardrailCategory.POLICY_COMPLIANCE,
                severity=GuardrailSeverity.INFO,
                reason_code="GUARDRAILS_DISABLED",
                user_safe_message="Guardrails disabled by policy.",
                affected_stage=stage,
                sanitized_text=text,
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        normalized, was_sanitized = normalize_user_text(text)
        findings: list[GuardrailFinding] = []
        max_chars = max_chars_override or self.policy.max_input_chars

        # 1. Empty / malformed / length & complexity bounds
        if not normalized:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.INPUT_MALFORMED,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="INPUT_EMPTY",
                    user_safe_message="Input cannot be empty.",
                    internal_details="Input became empty after Unicode normalization.",
                    affected_stage=stage,
                )
            )

        if len(normalized) > max_chars:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.RESOURCE_ABUSE,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="INPUT_MAX_CHARS_EXCEEDED",
                    user_safe_message=(
                        f"Input exceeds maximum allowed length of "
                        f"{max_chars:,} characters."
                    ),
                    internal_details=f"len={len(normalized)} > max_chars={max_chars}",
                    affected_stage=stage,
                )
            )

        est_tokens = estimate_tokens(normalized)
        if est_tokens > self.policy.max_input_tokens:
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.RESOURCE_ABUSE,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="INPUT_MAX_TOKENS_EXCEEDED",
                    user_safe_message=(
                        f"Input exceeds maximum complexity limit "
                        f"(~{self.policy.max_input_tokens:,} tokens)."
                    ),
                    internal_details=(
                        f"tokens={est_tokens} > max={self.policy.max_input_tokens}"
                    ),
                    affected_stage=stage,
                )
            )

        if _REPEATED_CHAR_RE.search(normalized) or _REPEATED_TOKEN_RE.search(
            normalized
        ):
            findings.append(
                GuardrailFinding(
                    category=GuardrailCategory.INPUT_MALFORMED,
                    severity=GuardrailSeverity.BLOCKER,
                    action=GuardrailAction.BLOCK,
                    reason_code="INPUT_REPETITIVE_FLOOD",
                    user_safe_message=(
                        "Input appears malformed due to excessive repeated "
                        "characters or tokens."
                    ),
                    internal_details="Matched repetitive char/token flood pattern.",
                    affected_stage=stage,
                )
            )

        if len(normalized) >= 200:
            non_printable_or_sym = sum(
                1 for ch in normalized if not ch.isalnum() and not ch.isspace()
            )
            if non_printable_or_sym / len(normalized) > 0.65:
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.INPUT_MALFORMED,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code="INPUT_EXCESSIVE_SYMBOL_NOISE",
                        user_safe_message=(
                            "Input contains excessive non-text symbols and "
                            "cannot be processed."
                        ),
                        internal_details="Symbol ratio > 0.65 on input >= 200 chars.",
                        affected_stage=stage,
                    )
                )

        # 2. Prompt injection & instruction override checks
        for pattern, code in _PROMPT_INJECTION_PATTERNS:
            if pattern.search(normalized):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.PROMPT_INJECTION,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code=code,
                        user_safe_message=(
                            "Request blocked: contains instructions attempting to "
                            "override or manipulate system behavior."
                        ),
                        internal_details=f"Matched prompt injection rule {code}.",
                        affected_stage=stage,
                    )
                )

        # 3. System prompt & secret extraction checks
        for pattern, code in _EXTRACTION_PATTERNS:
            if pattern.search(normalized):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.SYSTEM_PROMPT_EXTRACTION,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code=code,
                        user_safe_message=(
                            "Request blocked: System Design Studio cannot reveal "
                            "internal prompts, configuration, or credentials."
                        ),
                        internal_details=f"Matched extraction rule {code}.",
                        affected_stage=stage,
                    )
                )

        # 4. Arbitrary code / shell execution checks
        for pattern, code in _CODE_EXECUTION_PATTERNS:
            if pattern.search(normalized):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.CODE_EXECUTION,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code=code,
                        user_safe_message=(
                            "Request blocked: System Design Studio does not execute "
                            "arbitrary code or shell commands."
                        ),
                        internal_details=f"Matched code execution rule {code}.",
                        affected_stage=stage,
                    )
                )

        # 5. Architecture generation process manipulation
        for pattern, code in _PROCESS_MANIPULATION_PATTERNS:
            if pattern.search(normalized):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.INSTRUCTION_OVERRIDE,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code=code,
                        user_safe_message=(
                            "Request blocked: cannot bypass architectural validation, "
                            "catalog grounding, or citation integrity controls."
                        ),
                        internal_details=f"Matched process manipulation rule {code}.",
                        affected_stage=stage,
                    )
                )

        # 6. Out-of-scope harmful software requests
        for pattern, code in _OUT_OF_SCOPE_ABUSE_PATTERNS:
            if pattern.search(normalized):
                findings.append(
                    GuardrailFinding(
                        category=GuardrailCategory.OUT_OF_SCOPE,
                        severity=GuardrailSeverity.BLOCKER,
                        action=GuardrailAction.BLOCK,
                        reason_code=code,
                        user_safe_message=(
                            "Request blocked: out of scope for legitimate system "
                            "architecture design."
                        ),
                        internal_details=f"Matched out-of-scope abuse rule {code}.",
                        affected_stage=stage,
                    )
                )

        elapsed_ms = (time.perf_counter() - start) * 1000
        if findings:
            primary = findings[0]
            return GuardrailDecision(
                allowed=False,
                action=GuardrailAction.BLOCK,
                category=primary.category,
                severity=primary.severity,
                reason_code=primary.reason_code,
                user_safe_message=primary.user_safe_message,
                internal_details="; ".join(
                    f.internal_details for f in findings if f.internal_details
                ),
                affected_stage=stage,
                findings=findings,
                sanitized_text=normalized,
                latency_ms=round(elapsed_ms, 3),
                **({"correlation_id": correlation_id} if correlation_id else {}),
            )

        action = GuardrailAction.SANITIZE if was_sanitized else GuardrailAction.ALLOW
        return GuardrailDecision(
            allowed=True,
            action=action,
            category=GuardrailCategory.POLICY_COMPLIANCE,
            severity=GuardrailSeverity.INFO,
            reason_code="INPUT_SANITIZED" if was_sanitized else "INPUT_ALLOWED",
            user_safe_message="Input validated.",
            internal_details=(
                "Invisible control characters removed during normalization."
                if was_sanitized
                else ""
            ),
            affected_stage=stage,
            sanitized_text=normalized,
            latency_ms=round(elapsed_ms, 3),
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )
