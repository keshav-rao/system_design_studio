"""LLM Provider factory with LiteLLM gateway and backup fallback chain."""

import logging

from app.core.config import settings
from app.services.planner.providers.base import BaseLLMAdapter, LLMProviderError
from app.services.planner.providers.fallback_adapter import FallbackLLMAdapter
from app.services.planner.providers.litellm_adapter import LiteLLMAdapter
from app.services.planner.providers.mock_adapter import MockLLMAdapter
from app.services.planner.providers.ollama_adapter import OllamaAdapter
from app.services.planner.providers.vllm_adapter import VLLMAdapter

logger = logging.getLogger(__name__)


def _build_single_adapter(
    provider: str,
    *,
    base_url: str | None = None,
    model_name: str | None = None,
    api_key: str | None = None,
) -> BaseLLMAdapter:
    key = provider.lower()
    if key == "litellm":
        return LiteLLMAdapter(
            base_url=base_url, model_name=model_name, api_key=api_key
        )
    if key == "vllm":
        return VLLMAdapter(
            base_url=base_url, model_name=model_name, api_key=api_key
        )
    if key == "ollama":
        return OllamaAdapter(base_url=base_url, model_name=model_name)
    if key == "mock":
        return MockLLMAdapter()
    logger.warning("Unknown LLM_PROVIDER '%s'. Defaulting to MockLLMAdapter.", provider)
    return MockLLMAdapter()


def get_llm_adapter(provider_override: str | None = None) -> BaseLLMAdapter:
    """Return configured LLM adapter, optionally wrapped with a backup fallback provider."""
    provider = (provider_override or settings.LLM_PROVIDER).lower()

    if (
        settings.is_production
        and provider_override is None
        and provider not in ("vllm", "litellm")
    ):
        raise LLMProviderError(
            f"LLM_PROVIDER={provider!r} is disabled in production; configure 'litellm' or 'vllm'."
        )

    primary = _build_single_adapter(provider)
    fallback_provider = (settings.LLM_FALLBACK_PROVIDER or "").strip().lower()
    if provider_override is None and fallback_provider:
        if settings.is_production and fallback_provider == "mock":
            return primary
        secondary = _build_single_adapter(
            fallback_provider,
            base_url=settings.LLM_FALLBACK_BASE_URL,
            model_name=settings.LLM_FALLBACK_MODEL,
            api_key=settings.LLM_FALLBACK_API_KEY,
        )
        return FallbackLLMAdapter([primary, secondary])

    return primary


__all__ = [
    "BaseLLMAdapter",
    "FallbackLLMAdapter",
    "LLMProviderError",
    "LiteLLMAdapter",
    "MockLLMAdapter",
    "OllamaAdapter",
    "VLLMAdapter",
    "get_llm_adapter",
]
