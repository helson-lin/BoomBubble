"""Media client factory."""

from __future__ import annotations

from functools import lru_cache

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.volc_image import VolcArkImageClient
from boombuble.media.volc_video import VolcArkVideoClient

log = get_logger(__name__)


def _ark_key_and_base() -> tuple[str, str]:
    s = get_settings()
    key = s.volc_ark_api_key or s.volc_llm_api_key or ""
    # If LLM is also on ark, llm_api_key may be set via volc resolution
    if not key and s.llm_provider == "volcengine":
        key = s.llm_api_key
    base = (s.volc_ark_base_url or s.volc_llm_base_url or "https://ark.cn-beijing.volces.com/api/v3").rstrip(
        "/"
    )
    return key, base


@lru_cache
def get_image_client() -> VolcArkImageClient:
    s = get_settings()
    key, base = _ark_key_and_base()
    log.info("image_client_init", provider="volcengine", model=s.volc_image_model, has_key=bool(key))
    return VolcArkImageClient(
        api_key=key,
        base_url=base,
        model=s.volc_image_model,
        timeout_sec=s.volc_image_timeout_sec,
    )


@lru_cache
def get_video_client() -> VolcArkVideoClient:
    s = get_settings()
    key, base = _ark_key_and_base()
    log.info("video_client_init", provider="volcengine", model=s.volc_video_model, has_key=bool(key))
    return VolcArkVideoClient(
        api_key=key,
        base_url=base,
        model=s.volc_video_model,
        timeout_sec=s.volc_video_timeout_sec,
        poll_interval_sec=s.volc_video_poll_interval_sec,
        poll_timeout_sec=s.volc_video_poll_timeout_sec,
        max_retries=3,
    )
