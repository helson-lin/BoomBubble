"""Resolve TTS provider from settings."""

from __future__ import annotations

import json
from functools import lru_cache

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.provider_config import (
    effective_config,
    effective_execution_config,
    ensure_execution_enabled,
    get_default_provider,
)
from boombuble.tts.base import TTSProvider
from boombuble.tts.minimax import MiniMaxTTSProvider
from boombuble.tts.tencent import TencentTTSProvider

log = get_logger(__name__)


@lru_cache
def get_tts_provider(
    requested_provider: str | None = None,
    provider_snapshot_json: str | None = None,
) -> TTSProvider:
    settings = get_settings()
    provider = (requested_provider or "").strip().lower() or get_default_provider(
        "tts", settings.tts_provider
    )
    config = effective_config(provider, "tts")
    snapshot = None
    if provider_snapshot_json:
        try:
            snapshot = json.loads(provider_snapshot_json)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("invalid provider execution snapshot") from exc
        if not isinstance(snapshot, dict):
            raise RuntimeError("invalid provider execution snapshot")
        config = effective_execution_config(provider, "tts", snapshot)
    ensure_execution_enabled(provider, "tts", snapshot)
    log.info("tts_provider_init", provider=provider)

    if provider == "tencent":
        if not config.get("secret_id") or not config.get("secret_key"):
            raise RuntimeError(
                "TTS_PROVIDER=tencent but TENCENT_SECRET_ID / TENCENT_SECRET_KEY missing"
            )
        public_config = config.get("config") if isinstance(config.get("config"), dict) else {}

        def public_value(name: str, fallback):
            value = public_config.get(name)
            return fallback if value is None else value

        return TencentTTSProvider(
            secret_id=config.get("secret_id") or settings.tencent_secret_id,
            secret_key=config.get("secret_key") or settings.tencent_secret_key,
            voice_type=int(
                public_config.get("voice_type")
                or config.get("default_model")
                or settings.tencent_tts_voice_type
            ),
            region=public_config.get("region") or settings.tencent_tts_region,
            codec=str(public_value("codec", settings.tencent_tts_codec)),
            sample_rate=int(public_value("sample_rate", settings.tencent_tts_sample_rate)),
            speed=float(public_value("speed", settings.tencent_tts_speed)),
            volume=float(public_value("volume", settings.tencent_tts_volume)),
            project_id=int(public_value("provider_project_id", settings.tencent_tts_project_id)),
            timeout_sec=settings.tts_timeout_sec,
        )
    if provider == "minimax":
        if not config.get("api_key"):
            raise RuntimeError("MiniMax TTS 需要 API Key")
        return MiniMaxTTSProvider(
            api_key=str(config.get("api_key") or settings.minimax_llm_api_key),
            base_url=str(
                config.get("base_url") or settings.minimax_llm_base_url or "https://api.minimax.io"
            ),
            model=str(config.get("default_model") or settings.minimax_tts_model),
            timeout_sec=settings.tts_timeout_sec,
        )

    raise RuntimeError(
        f"TTS provider '{provider}' is not implemented yet. "
        "Set TTS_PROVIDER=tencent or TTS_PROVIDER=minimax."
    )
