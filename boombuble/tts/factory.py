"""Resolve TTS provider from settings."""

from __future__ import annotations

from functools import lru_cache

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.tts.base import TTSProvider
from boombuble.tts.tencent import TencentTTSProvider

log = get_logger(__name__)


@lru_cache
def get_tts_provider() -> TTSProvider:
    settings = get_settings()
    provider = settings.tts_provider
    log.info("tts_provider_init", provider=provider)

    if provider == "tencent":
        if not settings.tencent_secret_id or not settings.tencent_secret_key:
            raise RuntimeError(
                "TTS_PROVIDER=tencent but TENCENT_SECRET_ID / TENCENT_SECRET_KEY missing"
            )
        return TencentTTSProvider(
            secret_id=settings.tencent_secret_id,
            secret_key=settings.tencent_secret_key,
            voice_type=settings.tencent_tts_voice_type,
            region=settings.tencent_tts_region,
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
