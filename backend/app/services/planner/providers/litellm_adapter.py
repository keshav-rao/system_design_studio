"""LiteLLM OpenAI-compatible gateway adapter with model-level fallback routing."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.services.guardrails.audit import redact_sensitive_text
from app.services.planner.providers.base import BaseLLMAdapter, LLMProviderError
from app.services.planner.providers.ollama_adapter import clean_deepseek_r1_output

logger = logging.getLogger(__name__)


class LiteLLMAdapter(BaseLLMAdapter):
    """Calls a LiteLLM proxy gateway (https://docs.litellm.ai / litellm.com)."""

    def __init__(
        self,
        base_url: str | None = None,
        model_name: str | None = None,
        api_key: str | None = None,
        fallback_models: list[str] | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.base_url = (base_url or settings.LITELLM_BASE_URL).rstrip("/")
        self.model_name = model_name or settings.LITELLM_MODEL
        self.api_key = api_key if api_key is not None else settings.LITELLM_API_KEY
        if fallback_models is not None:
            self.fallback_models = fallback_models
        else:
            self.fallback_models = [
                m.strip()
                for m in settings.LITELLM_FALLBACK_MODELS.split(",")
                if m.strip()
            ]
        self.timeout = (
            timeout if timeout != 120.0 else settings.GUARDRAIL_LLM_TIMEOUT_SECONDS
        )

    async def is_available(self) -> bool:
        try:
            headers = (
                {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            )
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.base_url}/v1/models", headers=headers)
                return resp.status_code == 200
        except Exception:
            return False

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        url = f"{self.base_url}/v1/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": settings.GUARDRAIL_MAX_OUTPUT_TOKENS,
        }
        if self.fallback_models:
            payload["fallbacks"] = self.fallback_models

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                raw_text = data["choices"][0]["message"]["content"]
                return clean_deepseek_r1_output(raw_text)
        except Exception as exc:
            redacted = redact_sensitive_text(str(exc))
            logger.error("LiteLLM gateway call failed (%s)", redacted)
            raise LLMProviderError(
                "Primary LiteLLM gateway failed to generate a response."
            ) from exc
