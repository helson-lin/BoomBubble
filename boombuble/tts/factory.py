"""Resolve TTS provider from settings."""

from __future__ import annotations

from functools import lru_cache

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.provider_config import effective_config, ensure_enabled, get_default_provider
from boombuble.tts.base import TTSProvider
from boombuble.tts.tencent import TencentTTSProvider

log = get_logger(__name__)


@lru_cache
def get_tts_provider(requested_provider: str | None = None) -> TTSProvider:
    settings = get_settings()
    provider = (requested_provider or "").strip().lower() or get_default_provider(
        "tts", settings.tts_provider
    )
    config = effective_config(provider, "tts")
    ensure_enabled(provider, "tts")
    log.info("tts_provider_init", provider=provider)

    if provider == "tencent":
        if not config.get("secret_id") or not config.get("secret_key"):
            raise RuntimeError(
                "TTS_PROVIDER=tencent but TENCENT_SECRET_ID / TENCENT_SECRET_KEY missing"
            )
        return TencentTTSProvider(
            secret_id=config.get("secret_id") or settings.tencent_secret_id,
            secret_key=config.get("secret_key") or settings.tencent_secret_key,
            voice_type=int(
                config.get("config", {}).get("voice_type")
                or config.get("default_model")
                or settings.tencent_tts_voice_type
            ),
            region=config.get("config", {}).get("region") or settings.tencent_tts_region,
            codec=settings.tencent_tts_codec,
            sample_rate=settings.tencent_tts_sample_rate,
            speed=settings.tencent_tts_speed,
            volume=settings.tencent_tts_volume,
            project_id=settings.tencent_tts_project_id,
            timeout_sec=settings.tts_timeout_sec,
        )

    raise RuntimeError(
        f"TTS provider '{provider}' is not implemented yet. "
        "Set TTS_PROVIDER=tencent for 腾讯云精品音色."
    )
