"""Media client factory."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.apimart import APIMartClient
from boombuble.media.minimax import MiniMaxClient
from boombuble.media.tencent_image import (
    TencentAiartImageClient,
    TencentHunyuanImageClient,
    TencentTokenHubImageClient,
)
from boombuble.media.tencent_mps import TencentMpsVideoClient
from boombuble.media.volc_image import VolcArkImageClient
from boombuble.media.volc_video import VolcArkVideoClient
from boombuble.provider_config import (
    effective_config,
    effective_execution_config,
    ensure_execution_enabled,
    get_default_provider,
)

log = get_logger(__name__)


def _snapshot_config(
    provider: str,
    capability: str,
    snapshot_json: str | None,
) -> dict[str, Any]:
    if not snapshot_json:
        ensure_execution_enabled(provider, capability, None)
        return effective_config(provider, capability)
    try:
        snapshot = json.loads(snapshot_json)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("invalid provider execution snapshot") from exc
    if not isinstance(snapshot, dict):
        raise RuntimeError("invalid provider execution snapshot")
    configured = effective_execution_config(provider, capability, snapshot)
    ensure_execution_enabled(provider, capability, snapshot)
    return configured


def _ark_key_and_base(
    capability: str,
    configured: dict[str, Any] | None = None,
) -> tuple[str, str]:
    s = get_settings()
    key = s.volc_ark_api_key or s.volc_llm_api_key or ""
    # If LLM is also on ark, llm_api_key may be set via volc resolution
    if not key and s.llm_provider == "volcengine":
        key = s.llm_api_key
    base = (
        s.volc_ark_base_url or s.volc_llm_base_url or "https://ark.cn-beijing.volces.com/api/v3"
    ).rstrip("/")
    config = configured or effective_config("volcengine", capability)
    return config.get("api_key") or key, config.get("base_url") or base


@lru_cache
def get_image_client(
    provider: str | None = None,
    model: str | None = None,
    provider_snapshot_json: str | None = None,
):
    s = get_settings()
    selected = (provider or get_default_provider("image", s.image_provider)).strip().lower()
    configured = _snapshot_config(selected, "image", provider_snapshot_json)
    if selected == "tencent":
        selected_model = model or configured.get("default_model") or s.tencent_image_model
        execution_adapter = str(configured.get("execution_adapter") or "")
        adapter_config = (
            configured.get("adapter_config")
            if isinstance(configured.get("adapter_config"), dict)
            else {}
        )
        public_config = (
            configured.get("config") if isinstance(configured.get("config"), dict) else {}
        )
        if execution_adapter == "tencent_tokenhub" or (
            not execution_adapter and configured.get("api_key")
        ):
            log.info(
                "image_client_init",
                provider=selected,
                model=selected_model,
                has_key=True,
            )
            return TencentTokenHubImageClient(
                api_key=configured["api_key"],
                base_url=(
                    adapter_config.get("base_url")
                    or configured.get("base_url")
                    or s.tencent_tokenhub_base_url
                ),
                model=selected_model,
                version=adapter_config.get("api_version") or s.tencent_image_version,
                timeout_sec=s.tencent_image_timeout_sec,
                poll_interval_sec=s.volc_video_poll_interval_sec,
                poll_timeout_sec=s.volc_video_poll_timeout_sec,
            )
        if execution_adapter == "tencent_aiart" or (
            not execution_adapter and selected_model in {"hy-image-lite", "hy-image-v3.0"}
        ):
            aiart_base = str(
                adapter_config.get("base_url")
                or (
                    configured.get("base_url")
                    if execution_adapter or configured.get("config_id")
                    else ""
                )
                or public_config.get("aiart_base_url")
                or s.tencent_aiart_base_url
            )
            log.info(
                "image_client_init",
                provider=selected,
                protocol="tencent_aiart",
                model=selected_model,
                has_key=bool(configured.get("secret_id") and configured.get("secret_key")),
            )
            return TencentAiartImageClient(
                secret_id=configured.get("secret_id") or s.tencent_secret_id,
                secret_key=configured.get("secret_key") or s.tencent_secret_key,
                base_url=aiart_base,
                model=selected_model,
                region=adapter_config.get("region")
                or public_config.get("region")
                or s.tencent_image_region,
                version=adapter_config.get("api_version") or s.tencent_aiart_version,
                timeout_sec=s.tencent_image_timeout_sec,
                poll_interval_sec=s.volc_video_poll_interval_sec,
                poll_timeout_sec=s.volc_video_poll_timeout_sec,
            )
        log.info(
            "image_client_init",
            provider=selected,
            model=selected_model,
            has_key=bool(configured.get("secret_id") and configured.get("secret_key")),
        )
        return TencentHunyuanImageClient(
            secret_id=configured.get("secret_id") or s.tencent_secret_id,
            secret_key=configured.get("secret_key") or s.tencent_secret_key,
            base_url=adapter_config.get("base_url")
            or configured.get("base_url")
            or s.tencent_image_base_url,
            region=adapter_config.get("region")
            or public_config.get("region")
            or s.tencent_image_region,
            version=adapter_config.get("api_version")
            or public_config.get("hunyuan_version")
            or public_config.get("version")
            or s.tencent_image_version,
            timeout_sec=s.tencent_image_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.volc_video_poll_timeout_sec,
        )
    if selected == "minimax":
        log.info(
            "image_client_init",
            provider=selected,
            model=s.minimax_image_model,
            has_key=bool(s.minimax_llm_api_key),
        )
        return MiniMaxClient(
            api_key=configured.get("api_key") or s.minimax_llm_api_key,
            base_url=configured.get("base_url") or s.minimax_llm_base_url,
            image_model=configured.get("default_model") or s.minimax_image_model,
            video_model=s.minimax_video_model,
            timeout_sec=s.volc_image_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.volc_video_poll_timeout_sec,
        )
    if selected == "newapi":
        if not configured.get("default_model"):
            raise RuntimeError("NEWAPI_IMAGE_MODEL is required for NewAPI image generation")
        log.info(
            "image_client_init",
            provider=selected,
            model=s.newapi_image_model,
            has_key=bool(s.newapi_llm_api_key),
        )
        return VolcArkImageClient(
            api_key=configured.get("api_key") or s.newapi_llm_api_key,
            base_url=configured.get("base_url") or s.newapi_llm_base_url,
            model=configured.get("default_model") or s.newapi_image_model,
            timeout_sec=s.volc_image_timeout_sec,
        )
    if selected == "apimart":
        selected_model = model or configured.get("default_model") or s.apimart_image_model
        log.info(
            "image_client_init",
            provider=selected,
            model=selected_model,
            has_key=bool(configured.get("api_key") or s.apimart_api_key),
        )
        return APIMartClient(
            api_key=configured.get("api_key") or s.apimart_api_key,
            base_url=configured.get("base_url") or s.apimart_base_url,
            image_model=selected_model,
            video_model=s.apimart_video_model,
            timeout_sec=s.volc_image_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.apimart_poll_timeout_sec,
            task_query_retries=s.apimart_task_query_retries,
        )
    if selected not in ("volcengine", "demo"):
        raise ValueError(f"unsupported image provider: {selected}")
    key, base = _ark_key_and_base("image", configured)
    log.info(
        "image_client_init",
        provider="volcengine",
        model=configured.get("default_model") or s.volc_image_model,
        has_key=bool(key),
    )
    return VolcArkImageClient(
        api_key=key,
        base_url=base,
        model=configured.get("default_model") or s.volc_image_model,
        timeout_sec=s.volc_image_timeout_sec,
    )


@lru_cache
def get_video_client(
    provider: str | None = None,
    provider_snapshot_json: str | None = None,
):
    s = get_settings()
    selected = (provider or get_default_provider("video", s.video_provider)).strip().lower()
    configured = _snapshot_config(selected, "video", provider_snapshot_json)
    if selected == "tencent":
        log.info(
            "video_client_init",
            provider=selected,
            model=configured.get("default_model") or s.tencent_video_model,
            has_key=bool(configured.get("secret_id") and configured.get("secret_key")),
        )
        return TencentMpsVideoClient(
            secret_id=configured.get("secret_id") or s.tencent_secret_id,
            secret_key=configured.get("secret_key") or s.tencent_secret_key,
            base_url=configured.get("base_url") or s.tencent_video_base_url,
            model=configured.get("default_model") or s.tencent_video_model,
            region=configured.get("config", {}).get("region") or s.tencent_video_region,
            version=configured.get("config", {}).get("version") or s.tencent_video_version,
            timeout_sec=s.volc_video_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.volc_video_poll_timeout_sec,
        )
    if selected == "minimax":
        log.info(
            "video_client_init",
            provider=selected,
            model=s.minimax_video_model,
            has_key=bool(s.minimax_llm_api_key),
        )
        return MiniMaxClient(
            api_key=configured.get("api_key") or s.minimax_llm_api_key,
            base_url=configured.get("base_url") or s.minimax_llm_base_url,
            image_model=s.minimax_image_model,
            video_model=configured.get("default_model") or s.minimax_video_model,
            timeout_sec=s.volc_video_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.volc_video_poll_timeout_sec,
        )
    if selected == "apimart":
        selected_model = configured.get("default_model") or s.apimart_video_model
        log.info(
            "video_client_init",
            provider=selected,
            model=selected_model,
            has_key=bool(configured.get("api_key") or s.apimart_api_key),
        )
        return APIMartClient(
            api_key=configured.get("api_key") or s.apimart_api_key,
            base_url=configured.get("base_url") or s.apimart_base_url,
            image_model=s.apimart_image_model,
            video_model=selected_model,
            timeout_sec=s.volc_video_timeout_sec,
            poll_interval_sec=s.volc_video_poll_interval_sec,
            poll_timeout_sec=s.apimart_poll_timeout_sec,
            task_query_retries=s.apimart_task_query_retries,
        )
    if selected not in ("volcengine", "demo"):
        raise ValueError(f"unsupported video provider: {selected}")
    key, base = _ark_key_and_base("video", configured)
    log.info(
        "video_client_init",
        provider="volcengine",
        model=configured.get("default_model") or s.volc_video_model,
        has_key=bool(key),
    )
    return VolcArkVideoClient(
        api_key=key,
        base_url=base,
        model=configured.get("default_model") or s.volc_video_model,
        timeout_sec=s.volc_video_timeout_sec,
        poll_interval_sec=s.volc_video_poll_interval_sec,
        poll_timeout_sec=s.volc_video_poll_timeout_sec,
        max_retries=3,
    )
