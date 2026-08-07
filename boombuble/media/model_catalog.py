"""Selectable model catalog for agents and media nodes.

Image/video entries are currently executable through the existing media
adapters. LLM channel entries describe configured multimodal Chat Completions
endpoints and stay separate from image/video generation models.
"""

from __future__ import annotations

from typing import Any, Literal

from boombuble.config import get_settings

Kind = Literal["image", "video"]

LLM_CHANNELS: list[dict[str, Any]] = [
    {
        "id": "volcengine",
        "label": "火山方舟",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision"],
        "model_env": "VOLC_LLM_MODEL",
    },
    {
        "id": "tencent",
        "label": "腾讯混元",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision", "video_understanding"],
        "model_env": "TENCENT_LLM_MODEL",
    },
    {
        "id": "newapi",
        "label": "NewAPI",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision"],
        "model_env": "NEWAPI_LLM_MODEL",
    },
    {
        "id": "minimax",
        "label": "MiniMax",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision", "video_understanding"],
        "model_env": "MINIMAX_LLM_MODEL",
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "protocol": "openai_compatible",
        "capabilities": ["text"],
        "model_env": "DEEPSEEK_LLM_MODEL",
    },
]

# Curated list — keep in sync with models activated on the Ark console.
# resolutions: pixel sizes supported per model (drives the free-node picker).
IMAGE_MODELS: list[dict[str, Any]] = [
    {
        "id": "doubao-seedream-5-0-lite-260128",
        "label": "Seedream 5.0 Lite",
        "family": "seedream",
        "tier": "lite",
        "best_for": "性价比 / 默认商品图",
        "supports_reference_images": True,
        "max_reference_images": 4,
        "resolutions": [
            "1440x2560",
            "1728x2304",
            "2048x2048",
            "2304x1728",
            "2560x1440",
        ],
    },
    {
        "id": "doubao-seedream-5-0-260128",
        "label": "Seedream 5.0",
        "family": "seedream",
        "tier": "standard",
        "best_for": "更高画质商品图",
        "supports_reference_images": True,
        "max_reference_images": 4,
        "resolutions": [
            "1440x2560",
            "1728x2304",
            "2048x2048",
            "2304x1728",
            "2560x1440",
        ],
    },
    {
        "id": "doubao-seedream-4-0-250828",
        "label": "Seedream 4.0",
        "family": "seedream",
        "tier": "legacy",
        "best_for": "旧版兼容",
        "supports_reference_images": True,
        "max_reference_images": 4,
        "resolutions": ["1440x2560", "2048x2048", "2560x1440"],
    },
    {
        "id": "doubao-seedream-3-0-t2i-250415",
        "label": "Seedream 3.0 T2I",
        "family": "seedream",
        "tier": "legacy",
        "best_for": "纯文生图兜底",
        "resolutions": ["1440x2560", "2048x2048", "2560x1440"],
    },
]

VIDEO_MODELS: list[dict[str, Any]] = [
    {
        "id": "doubao-seedance-2-0-mini-260615",
        "label": "Seedance 2.0 Mini",
        "family": "seedance",
        "tier": "mini",
        "best_for": "默认图生视频 · 4–15s",
        "duration_min": 4,
        "duration_max": 15,
        "resolutions": ["720p", "1080p"],
        "modes": ["first_frame", "last_frame", "reference"],
        "supports_reference_images": True,
        "max_reference_images": 9,
    },
    {
        "id": "doubao-seedance-1-5-pro-251215",
        "label": "Seedance 1.5 Pro",
        "family": "seedance",
        "tier": "pro",
        "best_for": "更高画质（需控制台已开通）",
        "duration_min": 4,
        "duration_max": 12,
        "resolutions": ["720p", "1080p"],
        "modes": ["first_frame", "last_frame", "reference"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "doubao-seedance-1-0-pro-250528",
        "label": "Seedance 1.0 Pro",
        "family": "seedance",
        "tier": "legacy",
        "best_for": "旧版兼容",
        "duration_min": 5,
        "duration_max": 10,
        "resolutions": ["720p"],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
]


def list_image_models() -> list[dict[str, Any]]:
    default = get_settings().volc_image_model
    out = []
    for m in IMAGE_MODELS:
        row = dict(m)
        row["is_default"] = row["id"] == default
        out.append(row)
    # Ensure env default appears even if not in curated list
    if default and not any(r["id"] == default for r in out):
        out.insert(
            0,
            {
                "id": default,
                "label": default,
                "family": "custom",
                "tier": "env",
                "best_for": "环境变量默认",
                "is_default": True,
            },
        )
    return out


def list_video_models() -> list[dict[str, Any]]:
    default = get_settings().volc_video_model
    out = []
    for m in VIDEO_MODELS:
        row = dict(m)
        row["is_default"] = row["id"] == default
        out.append(row)
    if default and not any(r["id"] == default for r in out):
        out.insert(
            0,
            {
                "id": default,
                "label": default,
                "family": "custom",
                "tier": "env",
                "best_for": "环境变量默认",
                "is_default": True,
                "duration_min": 4,
                "duration_max": 15,
                "supports_reference_images": True,
                "max_reference_images": 1,
            },
        )
    return out


def catalog_payload() -> dict[str, Any]:
    s = get_settings()
    llm_channels: list[dict[str, Any]] = []
    for item in LLM_CHANNELS:
        channel = dict(item)
        base_url, api_key, model = s.resolved_llm(str(item["id"]))
        channel["base_url"] = base_url
        channel["model"] = model
        channel["models"] = [model] if model else []
        channel["configured"] = bool(base_url and api_key and model)
        channel["is_default"] = item["id"] == s.llm_provider
        # Metadata only: never expose API keys to the dashboard.
        llm_channels.append(channel)
    return {
        "llm": {
            "channels": llm_channels,
            "default_provider": s.llm_provider,
            "default_model": s.resolved_llm()[2],
        },
        "image_models": list_image_models(),
        "video_models": list_video_models(),
        "defaults": {
            "image_model": s.volc_image_model,
            "video_model": s.volc_video_model,
        },
    }


def normalize_model_id(model_id: str | None, *, kind: Kind) -> str | None:
    if not model_id or not str(model_id).strip():
        return None
    mid = str(model_id).strip()
    allowed = {m["id"] for m in (IMAGE_MODELS if kind == "image" else VIDEO_MODELS)}
    s = get_settings()
    if kind == "image":
        allowed.add(s.volc_image_model)
    else:
        allowed.add(s.volc_video_model)
    # Allow free-form Ark ids (user may have custom endpoints) if non-empty
    if mid in allowed or mid.startswith("doubao-") or mid.startswith("ep-"):
        return mid
    return mid  # still pass through — Ark will error if invalid
