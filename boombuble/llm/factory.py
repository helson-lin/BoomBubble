"""Resolve default LLM client from settings."""

from __future__ import annotations

from functools import lru_cache

from boombuble.config import get_settings
from boombuble.llm.base import LLMClient
from boombuble.llm.openai_compatible import OpenAICompatibleClient
from boombuble.logging_setup import get_logger

log = get_logger(__name__)


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    base_url, api_key, model = settings.resolved_llm()
    provider = settings.llm_provider

    log.info(
        "llm_client_init",
        provider=provider,
        base_url=base_url,
        model=model or "(unset)",
        has_key=bool(api_key),
    )

    # 火山方舟使用 OpenAI 兼容 Chat Completions
    if provider in ("volcengine", "openai_compatible"):
        return OpenAICompatibleClient(
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=provider,
            timeout_sec=settings.llm_timeout_sec,
            default_temperature=settings.llm_temperature,
            max_http_retries=settings.llm_http_retries,
        )

    raise ValueError(f"unsupported LLM provider: {provider}")
