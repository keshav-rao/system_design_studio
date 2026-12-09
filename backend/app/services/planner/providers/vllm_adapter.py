"""vLLM / OpenAI-compatible adapter for DeepSeek-R1-Distill-Qwen-32B."""

import logging

import httpx

from app.core.config import settings
from app.services.guardrails.audit import redact_sensitive_text
from app.services.planner.providers.base import BaseLLMAdapter, LLMProviderError
from app.services.planner.providers.ollama_adapter import clean_deepseek_r1_output

logger = logging.getLogger(__name__)


class VLLMAdapter(BaseLLMAdapter):
    """Adapter connecting to an OpenAI-compatible / vLLM inference server."""

    def __init__(
        self,
        base_url: str | None = None,
        model_name: str | None = None,
        api_key: str | None = None,
        timeout: float = 120.0,
        allow_mock_fallback: bool | None = None,
    ) -> None:
        self.base_url = (base_url or settings.LLM_BASE_URL).rstrip("/")
        self.model_name = model_name or settings.LLM_MODEL
        self.api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self.timeout = (
            timeout if timeout != 120.0 else settings.GUARDRAIL_LLM_TIMEOUT_SECONDS
        )
        self.allow_mock_fallback = (
            (not settings.is_production)
            if allow_mock_fallback is None
            else allow_mock_fallback
        )

    async def is_available(self) -> bool:
        """Check if vLLM server is responding."""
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
        """Call OpenAI-compatible chat completions endpoint."""
        if not self.allow_mock_fallback and not self.api_key:
            raise LLMProviderError(
                "External LLM provider API key is not configured."
            )

        url = f"{self.base_url}/v1/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": settings.GUARDRAIL_MAX_OUTPUT_TOKENS,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                raw_text = data["choices"][0]["message"]["content"]
                return clean_deepseek_r1_output(raw_text)
        except Exception as e:
            redacted = redact_sensitive_text(str(e))
            if not self.allow_mock_fallback:
                logger.error("External LLM generation failed (%s)", redacted)
                raise LLMProviderError(
                    "External LLM inference failed. Please retry shortly."
                ) from e
            logger.warning(
                "vLLM generation failed (%s). "
                "Falling back to MockLLMAdapter for seamless offline development.",
                redacted,
            )
            from app.services.planner.providers.mock_adapter import MockLLMAdapter

            return await MockLLMAdapter().generate(prompt, system_prompt, temperature)
