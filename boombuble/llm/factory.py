"""Resolve default LLM client from settings."""

from __future__ import annotations

import json
from functools import lru_cache

from boombuble.config import get_settings
from boombuble.llm.base import LLMClient
from boombuble.llm.openai_compatible import OpenAICompatibleClient
from boombuble.logging_setup import get_logger
from boombuble.provider_config import (
    effective_config,
    effective_execution_config,
    ensure_enabled,
    ensure_execution_enabled,
    get_default_provider,
)

log = get_logger(__name__)


@lru_cache
def get_llm_client(
    provider: str | None = None,
    provider_snapshot_json: str | None = None,
) -> LLMClient:
    settings = get_settings()
    selected_provider = (
        (provider or get_default_provider("llm", settings.llm_provider)).strip().lower()
    )
    snapshot = None
    if provider_snapshot_json:
        try:
            snapshot = json.loads(provider_snapshot_json)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("invalid provider execution snapshot") from exc
        if not isinstance(snapshot, dict):
            raise RuntimeError("invalid provider execution snapshot")
        config = effective_execution_config(selected_provider, "llm", snapshot)
        ensure_execution_enabled(selected_provider, "llm", snapshot)
    else:
        config = effective_config(selected_provider, "llm")
        ensure_enabled(selected_provider, "llm")
    base_url = config["base_url"]
    api_key = config["api_key"]
    model = config["default_model"]

    log.info(
        "llm_client_init",
        provider=selected_provider,
        base_url=base_url,
        model=model or "(unset)",
        has_key=bool(api_key),
    )

    # 火山方舟、腾讯混元、NewAPI、APIMart、MiniMax、DeepSeek currently all expose
    # the same Chat Completions contract. The client also preserves structured
    # multimodal content parts for vision-capable models.
    if selected_provider in (
        "volcengine",
        "tencent",
        "newapi",
        "apimart",
        "minimax",
        "deepseek",
        "openai_compatible",
    ):
        return OpenAICompatibleClient(
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=selected_provider,
            supports_multimodal=selected_provider != "deepseek",
            timeout_sec=settings.llm_timeout_sec,
            default_temperature=settings.llm_temperature,
            max_http_retries=settings.llm_http_retries,
        )

    raise ValueError(f"unsupported LLM provider: {selected_provider}")
