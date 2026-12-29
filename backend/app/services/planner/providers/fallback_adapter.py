"""Ordered fallback LLM adapter wrapping primary + backup provider chain."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from app.services.guardrails.audit import redact_sensitive_text
from app.services.planner.providers.base import BaseLLMAdapter, LLMProviderError

logger = logging.getLogger(__name__)


class FallbackLLMAdapter(BaseLLMAdapter):
    """Tries each configured LLM adapter in order until one succeeds."""

    def __init__(self, providers: Sequence[BaseLLMAdapter]) -> None:
        if not providers:
            raise ValueError("FallbackLLMAdapter requires at least one provider.")
        self.providers = list(providers)

    async def is_available(self) -> bool:
        for provider in self.providers:
            try:
                if await provider.is_available():
                    return True
            except Exception:
                continue
        return False

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        errors: list[str] = []
        for idx, provider in enumerate(self.providers):
            name = type(provider).__name__
            try:
                return await provider.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                )
            except Exception as exc:
                redacted = redact_sensitive_text(str(exc))
                errors.append(f"{name}: {redacted}")
                if idx < len(self.providers) - 1:
                    logger.warning(
                        "Primary LLM provider %s failed (%s); failing over to %s",
                        name,
                        redacted,
                        type(self.providers[idx + 1]).__name__,
                    )
        raise LLMProviderError(
            "All configured LLM providers failed (" + "; ".join(errors) + ")"
        )
