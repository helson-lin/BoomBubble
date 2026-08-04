"""Per-job / global pipeline feature flags (TTS optional, Seedance audio, …)."""

from __future__ import annotations

from typing import Any

from boombuble.config import get_settings
from boombuble.media.model_catalog import normalize_model_id


def resolve_image_model(
    *,
    input_data: dict[str, Any] | None = None,
    job_meta: dict[str, Any] | None = None,
    product_brief: dict[str, Any] | None = None,
) -> str:
    """Image model for process_assets (Seedream).

    Priority: input_data > job_meta > product_brief > settings.volc_image_model
    """
    for bag in (input_data, job_meta, product_brief):
        if not isinstance(bag, dict):
            continue
        for key in ("image_model", "volc_image_model"):
            if bag.get(key):
                mid = normalize_model_id(str(bag[key]), kind="image")
                if mid:
                    return mid
        pipeline = bag.get("pipeline")
        if isinstance(pipeline, dict) and pipeline.get("image_model"):
            mid = normalize_model_id(str(pipeline["image_model"]), kind="image")
            if mid:
                return mid
        extra = bag.get("extra")
        if isinstance(extra, dict) and extra.get("image_model"):
            mid = normalize_model_id(str(extra["image_model"]), kind="image")
            if mid:
                return mid
    return get_settings().volc_image_model


def resolve_video_model(
    *,
    input_data: dict[str, Any] | None = None,
    job_meta: dict[str, Any] | None = None,
    product_brief: dict[str, Any] | None = None,
) -> str:
    """Video model for compose_video (Seedance).

    Priority: input_data > job_meta > product_brief > settings.volc_video_model
    """
    for bag in (input_data, job_meta, product_brief):
        if not isinstance(bag, dict):
            continue
        for key in ("video_model", "volc_video_model"):
            if bag.get(key):
                mid = normalize_model_id(str(bag[key]), kind="video")
                if mid:
                    return mid
        pipeline = bag.get("pipeline")
        if isinstance(pipeline, dict) and pipeline.get("video_model"):
            mid = normalize_model_id(str(pipeline["video_model"]), kind="video")
            if mid:
                return mid
        extra = bag.get("extra")
        if isinstance(extra, dict) and extra.get("video_model"):
            mid = normalize_model_id(str(extra["video_model"]), kind="video")
            if mid:
                return mid
    return get_settings().volc_video_model


def resolve_tts_enabled(
    *,
    input_data: dict[str, Any] | None = None,
    job_meta: dict[str, Any] | None = None,
    product_brief: dict[str, Any] | None = None,
) -> bool:
    """TTS is optional — not required when video model generates native audio.

    Priority: input_data > job_meta > product_brief.pipeline > settings.tts_enabled
    """
    for bag in (input_data, job_meta, product_brief):
        if not isinstance(bag, dict):
            continue
        if "tts_enabled" in bag and bag["tts_enabled"] is not None:
            return bool(bag["tts_enabled"])
        pipeline = bag.get("pipeline")
        if isinstance(pipeline, dict) and pipeline.get("tts_enabled") is not None:
            return bool(pipeline["tts_enabled"])
    return bool(get_settings().tts_enabled)


def resolve_seedance_generate_audio(
    *,
    tts_enabled: bool | None = None,
    input_data: dict[str, Any] | None = None,
    job_meta: dict[str, Any] | None = None,
) -> bool:
    """Whether Seedance should emit native audio (人声/音效/BGM).

    Explicit VOLC_VIDEO_GENERATE_AUDIO wins; else auto = not tts_enabled
    (avoid double tracks when external TTS will be muxed).
    """
    settings = get_settings()
    if settings.volc_video_generate_audio is not None:
        return bool(settings.volc_video_generate_audio)
    for bag in (input_data, job_meta):
        if isinstance(bag, dict) and bag.get("generate_audio") is not None:
            return bool(bag["generate_audio"])
    if tts_enabled is None:
        tts_enabled = resolve_tts_enabled(input_data=input_data, job_meta=job_meta)
    return not bool(tts_enabled)
