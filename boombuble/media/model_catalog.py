"""Selectable model catalog for agents and media nodes.

Image/video entries are currently executable through the existing media
adapters. LLM channel entries describe configured multimodal Chat Completions
endpoints and stay separate from image/video generation models.
"""

from __future__ import annotations

from typing import Any, Literal

from boombuble.config import get_settings
from boombuble.provider_config import (
    effective_config,
    get_default_provider,
    get_provider_override,
    provider_available,
)

Kind = Literal["image", "video"]
PROCESSING_KINDS = ("remove_background", "outpaint", "upscale", "inpaint")
COMMON_VIDEO_ASPECT_RATIOS = [
    "16:9",
    "9:16",
    "1:1",
    "4:3",
    "3:4",
    "21:9",
]
COMMON_APIMART_IMAGE_RATIOS = [
    "auto",
    "1:1",
    "3:2",
    "2:3",
    "4:3",
    "3:4",
    "5:4",
    "4:5",
    "16:9",
    "9:16",
    "21:9",
]


def _duration_map(resolutions: list[str], durations: list[int]) -> dict[str, list[int]]:
    return {resolution: list(durations) for resolution in resolutions}


MEDIA_CHANNELS: dict[str, dict[str, dict[str, Any]]] = {
    "image": {
        "volcengine": {
            "id": "volcengine",
            "label": "火山方舟",
            "protocol": "ark",
            "capabilities": ["text_to_image", "image_to_image", "reference_images"],
        },
        "tencent": {
            "id": "tencent",
            "label": "腾讯混元",
            "protocol": "tencent_cloud_api",
            "capabilities": ["text_to_image", "reference_image"],
        },
        "minimax": {
            "id": "minimax",
            "label": "MiniMax",
            "protocol": "minimax_native",
            "capabilities": ["text_to_image"],
        },
        "newapi": {
            "id": "newapi",
            "label": "NewAPI",
            "protocol": "openai_compatible",
            "capabilities": ["text_to_image", "reference_images"],
        },
        "apimart": {
            "id": "apimart",
            "label": "APIMart",
            "protocol": "apimart_async",
            "capabilities": ["text_to_image", "image_to_image", "reference_images"],
        },
    },
    "video": {
        "volcengine": {
            "id": "volcengine",
            "label": "火山方舟",
            "protocol": "ark",
            "capabilities": ["image_to_video", "reference_images"],
        },
        "minimax": {
            "id": "minimax",
            "label": "MiniMax",
            "protocol": "minimax_native",
            "capabilities": ["image_to_video", "first_frame"],
        },
        "apimart": {
            "id": "apimart",
            "label": "APIMart",
            "protocol": "apimart_async",
            "capabilities": ["text_to_video", "image_to_video", "reference_images"],
        },
        "tencent": {
            "id": "tencent",
            "label": "腾讯云",
            "protocol": "tencent_mps",
            "capabilities": [
                "text_to_video",
                "image_to_video",
                "first_last_frame",
                "native_audio",
            ],
        },
    },
}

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
        "id": "apimart",
        "label": "APIMart",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision"],
        "model_env": "APIMART_LLM_MODEL",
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
    {
        "id": "openai_compatible",
        "label": "OpenAI 兼容",
        "protocol": "openai_compatible",
        "capabilities": ["text", "vision"],
        "model_env": "LLM_MODEL",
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

for _model in IMAGE_MODELS:
    _model.setdefault("provider", "volcengine")

VIDEO_MODELS: list[dict[str, Any]] = [
    {
        "id": "doubao-seedance-2-0-mini-260615",
        "label": "Seedance 2.0 Mini",
        "family": "seedance",
        "tier": "mini",
        "best_for": "高频图生视频 · 4–15s",
        "duration_min": 4,
        "duration_max": 15,
        "duration_options": list(range(4, 16)),
        "default_duration": 5,
        "resolutions": ["480p", "720p"],
        "default_resolution": "720p",
        "resolution_duration_options": _duration_map(["480p", "720p"], list(range(4, 16))),
        "aspect_ratios": COMMON_VIDEO_ASPECT_RATIOS,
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
        "duration_min": 2,
        "duration_max": 12,
        "duration_options": list(range(2, 13)),
        "default_duration": 5,
        "resolutions": ["480p", "720p", "1080p"],
        "default_resolution": "720p",
        "resolution_duration_options": _duration_map(["480p", "720p", "1080p"], list(range(2, 13))),
        "aspect_ratios": [*COMMON_VIDEO_ASPECT_RATIOS, "adaptive"],
        "modes": ["first_frame", "last_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "doubao-seedance-1-0-pro-250528",
        "label": "Seedance 1.0 Pro",
        "family": "seedance",
        "tier": "legacy",
        "best_for": "旧版兼容",
        "duration_min": 2,
        "duration_max": 12,
        "duration_options": list(range(2, 13)),
        "default_duration": 5,
        "resolutions": ["480p", "720p", "1080p"],
        "default_resolution": "720p",
        "resolution_duration_options": _duration_map(["480p", "720p", "1080p"], list(range(2, 13))),
        "aspect_ratios": COMMON_VIDEO_ASPECT_RATIOS,
        "modes": ["first_frame", "last_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
]

for _model in VIDEO_MODELS:
    _model.setdefault("provider", "volcengine")

TENCENT_IMAGE_MODELS: list[dict[str, Any]] = [
    {
        "id": "hy-image-lite",
        "label": "HY-Image-Lite",
        "family": "hunyuan-image",
        "tier": "fast",
        "best_for": "极速电商素材与批量出图",
        "provider": "tencent",
        "supports_reference_images": False,
        "max_reference_images": 0,
        "resolutions": ["1024x1024", "720x1280", "1280x720", "768x1024", "1024x768"],
    },
    {
        "id": "hy-image-v3.0",
        "label": "HY-Image-V3.0",
        "family": "hunyuan-image",
        "tier": "quality",
        "best_for": "复杂语义、文字排版与参考图生成",
        "provider": "tencent",
        "supports_reference_images": True,
        "max_reference_images": 3,
        "resolutions": ["1024x1024", "720x1280", "1280x720", "768x1024", "1024x768"],
    },
]

APIMART_IMAGE_MODELS: list[dict[str, Any]] = [
    {
        "id": "gpt-image-2",
        "label": "GPT-Image-2",
        "family": "gpt-image",
        "tier": "quality",
        "best_for": "高质量文生图、图生图与多图融合",
        "provider": "apimart",
        "aspect_ratios": [
            "auto",
            "1:1",
            "3:2",
            "2:3",
            "4:3",
            "3:4",
            "5:4",
            "4:5",
            "16:9",
            "9:16",
            "2:1",
            "1:2",
            "3:1",
            "1:3",
            "21:9",
            "9:21",
        ],
        "resolutions": ["1k", "2k", "4k"],
        "default_resolution": "1k",
        "supports_reference_images": True,
        "max_reference_images": 16,
    },
    {
        "id": "gemini-3.1-flash-image-preview",
        "label": "Nano Banana 2",
        "family": "gemini-image",
        "tier": "fast",
        "best_for": "快速多参考图生成与极端比例",
        "provider": "apimart",
        "aspect_ratios": [
            *COMMON_APIMART_IMAGE_RATIOS,
            "1:4",
            "4:1",
            "1:8",
            "8:1",
        ],
        "resolutions": ["0.5K", "1K", "2K", "4K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gemini-3.1-flash-image-preview-official",
        "label": "Nano Banana 2 官方",
        "family": "gemini-image",
        "tier": "official",
        "best_for": "Google 官方渠道的多参考图生成",
        "provider": "apimart",
        "aspect_ratios": [
            *COMMON_APIMART_IMAGE_RATIOS,
            "1:4",
            "4:1",
            "1:8",
            "8:1",
        ],
        "resolutions": ["0.5K", "1K", "2K", "4K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gemini-3-pro-image-preview",
        "label": "Nano Banana Pro",
        "family": "gemini-image",
        "tier": "quality",
        "best_for": "高质量专业图像与多参考图生成",
        "provider": "apimart",
        "aspect_ratios": COMMON_APIMART_IMAGE_RATIOS,
        "resolutions": ["1K", "2K", "4K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gemini-3-pro-image-preview-official",
        "label": "Nano Banana Pro 官方",
        "family": "gemini-image",
        "tier": "official",
        "best_for": "Google 官方渠道的专业图像生成",
        "provider": "apimart",
        "aspect_ratios": COMMON_APIMART_IMAGE_RATIOS,
        "resolutions": ["1K", "2K", "4K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gemini-2.5-flash-image-preview",
        "label": "Nano Banana",
        "family": "gemini-image",
        "tier": "legacy",
        "best_for": "快速 1K 图像生成",
        "provider": "apimart",
        "aspect_ratios": COMMON_APIMART_IMAGE_RATIOS,
        "resolutions": ["1K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gemini-2.5-flash-image-preview-official",
        "label": "Nano Banana 官方",
        "family": "gemini-image",
        "tier": "official",
        "best_for": "Google 官方渠道的快速 1K 图像生成",
        "provider": "apimart",
        "aspect_ratios": COMMON_APIMART_IMAGE_RATIOS,
        "resolutions": ["1K"],
        "default_resolution": "1K",
        "supports_reference_images": True,
        "max_reference_images": 14,
    },
    {
        "id": "gpt-4o-image",
        "label": "GPT-4o Image",
        "family": "gpt-image",
        "tier": "legacy",
        "best_for": "APIMart 快速开始兼容模型",
        "provider": "apimart",
        "aspect_ratios": ["1:1", "16:9", "9:16"],
        "supports_reference_images": False,
        "max_reference_images": 0,
    },
]

TENCENT_VIDEO_MODELS: list[dict[str, Any]] = [
    {
        "id": "kling-video-v3",
        "label": "Kling Video V3",
        "family": "kling",
        "tier": "quality",
        "best_for": "音画同出、首帧与首尾帧视频",
        "provider": "tencent",
        "duration_min": 3,
        "duration_max": 15,
        "duration_options": list(range(3, 16)),
        "default_duration": 5,
        "resolutions": ["720P", "1080P", "4K"],
        "default_resolution": "720P",
        "resolution_duration_options": _duration_map(["720P", "1080P", "4K"], list(range(3, 16))),
        # Tencent's AspectRatio field is text-to-video only for Kling. This
        # application currently executes Kling with a first/last frame.
        "aspect_ratios": [],
        "modes": ["first_frame", "last_frame"],
        "supports_reference_images": True,
        "max_reference_images": 2,
    },
    {
        "id": "minimax-video-v2.3",
        "label": "MiniMax Video V2.3",
        "family": "hailuo",
        "tier": "fast",
        "best_for": "6 秒文生视频与图生视频",
        "provider": "tencent",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["768P", "1080P"],
        "default_resolution": "768P",
        "resolution_duration_options": {"768P": [6, 10], "1080P": [6]},
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "vidu-video-q3",
        "label": "Vidu Video Q3",
        "family": "vidu",
        "tier": "reference",
        "best_for": "多主体参考与音画视频",
        "provider": "tencent",
        "duration_min": 1,
        "duration_max": 10,
        "duration_options": list(range(1, 11)),
        "default_duration": 5,
        "resolutions": ["720P", "1080P"],
        "default_resolution": "720P",
        "resolution_duration_options": _duration_map(["720P", "1080P"], list(range(1, 11))),
        "aspect_ratios": ["16:9", "9:16", "1:1"],
        "modes": ["reference"],
        "supports_reference_images": True,
        "max_reference_images": 7,
    },
]


MINIMAX_VIDEO_MODELS: list[dict[str, Any]] = [
    {
        "id": "MiniMax-H3",
        "label": "MiniMax H3",
        "family": "hailuo",
        "tier": "quality",
        "best_for": "H3 首帧图生视频（V2）",
        "provider": "minimax",
        "duration_min": 4,
        "duration_max": 15,
        "duration_options": list(range(4, 16)),
        "default_duration": 5,
        "resolutions": ["768P", "2K"],
        "default_resolution": "768P",
        "resolution_duration_options": {
            "768P": list(range(4, 16)),
            "2K": list(range(4, 16)),
        },
        "aspect_ratios": ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "MiniMax-Hailuo-2.3",
        "label": "MiniMax Hailuo 2.3",
        "family": "hailuo",
        "tier": "quality",
        "best_for": "高质量文生/图生视频",
        "provider": "minimax",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["768P", "1080P"],
        "default_resolution": "768P",
        "resolution_duration_options": {"768P": [6, 10], "1080P": [6]},
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "MiniMax-Hailuo-2.3-Fast",
        "label": "MiniMax Hailuo 2.3 Fast",
        "family": "hailuo",
        "tier": "fast",
        "best_for": "高性价比图生视频",
        "provider": "minimax",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["768P", "1080P"],
        "default_resolution": "768P",
        "resolution_duration_options": {"768P": [6, 10], "1080P": [6]},
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "MiniMax-Hailuo-02",
        "label": "MiniMax Hailuo 02",
        "family": "hailuo",
        "tier": "legacy",
        "best_for": "兼容 512P 图生视频",
        "provider": "minimax",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["512P", "768P", "1080P"],
        "default_resolution": "768P",
        "resolution_duration_options": {
            "512P": [6, 10],
            "768P": [6, 10],
            "1080P": [6],
        },
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
]


APIMART_VIDEO_MODELS: list[dict[str, Any]] = [
    {
        "id": "doubao-seedance-2.0",
        "label": "APIMart Seedance 2.0",
        "family": "seedance",
        "tier": "quality",
        "best_for": "APIMart 多模态参考与有声视频",
        "provider": "apimart",
        "duration_min": 5,
        "duration_max": 15,
        "duration_options": list(range(5, 16)),
        "default_duration": 5,
        "resolutions": ["480p", "720p", "1080p", "4k"],
        "default_resolution": "720p",
        "resolution_duration_options": _duration_map(
            ["480p", "720p", "1080p", "4k"], list(range(5, 16))
        ),
        "aspect_ratios": [*COMMON_VIDEO_ASPECT_RATIOS, "adaptive"],
        "modes": ["first_frame", "last_frame", "reference"],
        "supports_reference_images": True,
        "max_reference_images": 9,
    },
    {
        "id": "doubao-seedance-2.0-fast",
        "label": "APIMart Seedance 2.0 Fast",
        "family": "seedance",
        "tier": "fast",
        "best_for": "APIMart 快速有声视频",
        "provider": "apimart",
        "duration_min": 5,
        "duration_max": 15,
        "duration_options": list(range(5, 16)),
        "default_duration": 5,
        "resolutions": ["480p", "720p"],
        "default_resolution": "720p",
        "resolution_duration_options": _duration_map(["480p", "720p"], list(range(5, 16))),
        "aspect_ratios": [*COMMON_VIDEO_ASPECT_RATIOS, "adaptive"],
        "modes": ["first_frame", "last_frame", "reference"],
        "supports_reference_images": True,
        "max_reference_images": 9,
    },
    {
        "id": "MiniMax-Hailuo-2.3",
        "label": "APIMart MiniMax Hailuo 2.3",
        "family": "hailuo",
        "tier": "quality",
        "best_for": "APIMart 高质量图生视频",
        "provider": "apimart",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["768p", "1080p"],
        "default_resolution": "768p",
        "resolution_duration_options": {"768p": [6, 10], "1080p": [6]},
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "MiniMax-Hailuo-2.3-Fast",
        "label": "APIMart MiniMax Hailuo 2.3 Fast",
        "family": "hailuo",
        "tier": "fast",
        "best_for": "APIMart 快速图生视频",
        "provider": "apimart",
        "duration_min": 6,
        "duration_max": 10,
        "duration_options": [6, 10],
        "default_duration": 6,
        "resolutions": ["768p", "1080p"],
        "default_resolution": "768p",
        "resolution_duration_options": {"768p": [6, 10], "1080p": [6]},
        "aspect_ratios": [],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
]


def get_image_model_spec(
    model_id: str | None, provider: str | None = None
) -> dict[str, Any] | None:
    """Return the documented capability row for a known image model."""

    model = str(model_id or "").strip()
    selected_provider = str(provider or "").strip().lower()
    catalogs = [*IMAGE_MODELS, *TENCENT_IMAGE_MODELS, *APIMART_IMAGE_MODELS]
    return next(
        (
            dict(item)
            for item in catalogs
            if item["id"].lower() == model.lower()
            and (
                not selected_provider
                or str(item.get("provider") or "volcengine") == selected_provider
            )
        ),
        None,
    )


def validate_image_parameters(
    *,
    model_id: str | None,
    provider: str | None = None,
    resolution: str | None = None,
    aspect_ratio: str | None = None,
    reference_count: int = 0,
) -> dict[str, Any] | None:
    """Validate image parameters for documented models."""

    spec = get_image_model_spec(model_id, provider)
    if spec is None:
        return None
    resolutions = [str(item) for item in spec.get("resolutions") or []]
    ratio_options = [str(item) for item in spec.get("aspect_ratios") or []]
    selected_resolution = str(resolution or "").strip()
    selected_ratio = str(aspect_ratio or "").strip().replace("：", ":")
    max_references = int(spec.get("max_reference_images") or 0)
    problems: list[str] = []
    if selected_resolution and resolutions and selected_resolution not in resolutions:
        problems.append(f"分辨率仅支持 {', '.join(resolutions)}")
    if selected_ratio and ratio_options and selected_ratio not in ratio_options:
        problems.append(f"比例仅支持 {', '.join(ratio_options)}")
    if reference_count > max_references:
        problems.append(f"参考图最多支持 {max_references} 张")
    if not problems:
        return None
    return {
        "error": "image_model_constraint",
        "message": f"{spec.get('label') or spec['id']} 参数不符合模型要求：{'；'.join(problems)}",
        "model": spec["id"],
        "capabilities": spec,
    }


def get_video_model_spec(
    model_id: str | None, provider: str | None = None
) -> dict[str, Any] | None:
    """Return the authoritative capability row for a known video model."""

    model = str(model_id or "").strip()
    selected_provider = str(provider or "").strip().lower()
    catalogs = [
        *VIDEO_MODELS,
        *TENCENT_VIDEO_MODELS,
        *MINIMAX_VIDEO_MODELS,
        *APIMART_VIDEO_MODELS,
    ]
    return next(
        (
            dict(item)
            for item in catalogs
            if item["id"].lower() == model.lower()
            and (
                not selected_provider
                or str(item.get("provider") or "volcengine") == selected_provider
            )
        ),
        None,
    )


def validate_video_parameters(
    *,
    model_id: str | None,
    provider: str | None = None,
    duration: int | None = None,
    resolution: str | None = None,
    aspect_ratio: str | None = None,
) -> dict[str, Any] | None:
    """Validate a known model without constraining administrator-defined models."""

    spec = get_video_model_spec(model_id, provider)
    if spec is None:
        return None
    durations = [int(item) for item in spec.get("duration_options") or []]
    resolutions = [str(item) for item in spec.get("resolutions") or []]
    ratio_options = [str(item) for item in spec.get("aspect_ratios") or []]
    selected_resolution = str(resolution or "").strip()
    selected_ratio = str(aspect_ratio or "").strip().replace("：", ":")
    selected_duration = int(duration) if duration is not None else None
    problems: list[str] = []
    if selected_resolution and resolutions and selected_resolution not in resolutions:
        problems.append(f"分辨率仅支持 {', '.join(resolutions)}")
    if selected_duration is not None and durations and selected_duration not in durations:
        problems.append(f"单段时长仅支持 {', '.join(f'{item}s' for item in durations)}")
    resolution_durations = spec.get("resolution_duration_options") or {}
    allowed_for_resolution = resolution_durations.get(selected_resolution) or []
    if (
        selected_resolution
        and selected_duration is not None
        and allowed_for_resolution
        and selected_duration not in allowed_for_resolution
    ):
        problems.append(
            f"{selected_resolution} 仅支持 "
            + ", ".join(f"{item}s" for item in allowed_for_resolution)
        )
    if selected_ratio and ratio_options and selected_ratio not in ratio_options:
        problems.append(f"比例仅支持 {', '.join(ratio_options)}")
    if not problems:
        return None
    return {
        "error": "video_model_constraint",
        "message": f"{spec.get('label') or spec['id']} 参数不符合模型要求：{'；'.join(problems)}",
        "model": spec["id"],
        "capabilities": spec,
    }


def list_image_models() -> list[dict[str, Any]]:
    settings = get_settings()
    default_provider = get_default_provider("image", settings.image_provider)
    default = (
        effective_config(default_provider, "image").get("default_model")
        or settings.volc_image_model
    )
    managed_volc = get_provider_override("volcengine", "image")
    managed_volc_models = (
        {
            str(item)
            for item in [
                *(managed_volc.get("models") or []),
                managed_volc.get("default_model"),
            ]
            if item
        }
        if managed_volc is not None
        else None
    )
    out = []
    for m in IMAGE_MODELS:
        if managed_volc_models is not None and m["id"] not in managed_volc_models:
            continue
        row = dict(m)
        row["is_default"] = default_provider == "volcengine" and row["id"] == default
        out.append(row)
    # Ensure env default appears even if not in curated list
    if default_provider == "volcengine" and default and not any(r["id"] == default for r in out):
        out.insert(
            0,
            {
                "id": default,
                "label": default,
                "family": "custom",
                "tier": "env",
                "best_for": "环境变量默认",
                "is_default": True,
                "provider": "volcengine",
            },
        )
    s = get_settings()
    for provider, fallback_model, label, best_for in (
        (
            "tencent",
            s.tencent_image_model,
            "腾讯混元生图",
            "腾讯 TokenHub 混元生图",
        ),
        ("minimax", s.minimax_image_model, "MiniMax Image", "MiniMax 原生生图"),
        ("newapi", s.newapi_image_model, s.newapi_image_model, "NewAPI 图片生成兼容端点"),
        (
            "apimart",
            s.apimart_image_model,
            "APIMart Image",
            "APIMart 异步图片生成",
        ),
    ):
        model = effective_config(provider, "image").get("default_model") or fallback_model
        if (
            model
            and _channel_configured(provider, kind="image")
            and not any(row["id"] == model and row.get("provider") == provider for row in out)
        ):
            spec = get_image_model_spec(model, provider) or {}
            out.append(
                {
                    **spec,
                    "id": model,
                    "label": spec.get("label") or label or model,
                    "family": spec.get("family") or "custom",
                    "tier": spec.get("tier") or "channel",
                    "best_for": spec.get("best_for") or best_for,
                    "provider": provider,
                    "is_default": provider == default_provider and model == default,
                    "supports_reference_images": spec.get(
                        "supports_reference_images",
                        provider in {"volcengine", "tencent", "newapi", "apimart"},
                    ),
                    "max_reference_images": spec.get(
                        "max_reference_images", 9 if provider == "apimart" else 1
                    ),
                }
            )
        configured = effective_config(provider, "image")
        for custom_model in configured.get("models") or []:
            if not any(
                row["id"] == custom_model and row.get("provider") == provider for row in out
            ):
                spec = get_image_model_spec(custom_model, provider) or {}
                out.append(
                    {
                        **spec,
                        "id": custom_model,
                        "label": spec.get("label") or custom_model,
                        "family": spec.get("family") or "custom",
                        "tier": spec.get("tier") or "channel",
                        "best_for": spec.get("best_for") or f"{label or provider} 管理员配置",
                        "provider": provider,
                        "is_default": (provider == default_provider and custom_model == default),
                        "supports_reference_images": spec.get(
                            "supports_reference_images",
                            provider in {"volcengine", "tencent", "newapi", "apimart"},
                        ),
                        "max_reference_images": spec.get(
                            "max_reference_images", 9 if provider == "apimart" else 1
                        ),
                    }
                )
    volc_config = effective_config("volcengine", "image")
    volc_models = list(volc_config.get("models") or [])
    if volc_config.get("default_model") and volc_config["default_model"] not in volc_models:
        volc_models.insert(0, volc_config["default_model"])
    for custom_model in volc_models:
        if not any(row["id"] == custom_model for row in out):
            out.append(
                {
                    "id": custom_model,
                    "label": custom_model,
                    "family": "custom",
                    "tier": "channel",
                    "best_for": "火山方舟管理员配置",
                    "provider": "volcengine",
                    "is_default": (default_provider == "volcengine" and custom_model == default),
                    "supports_reference_images": True,
                    "max_reference_images": 4,
                }
            )
    return out


def list_video_models() -> list[dict[str, Any]]:
    settings = get_settings()
    default_provider = get_default_provider("video", settings.video_provider)
    default = (
        effective_config(default_provider, "video").get("default_model")
        or settings.volc_video_model
    )
    managed_volc = get_provider_override("volcengine", "video")
    managed_volc_models = (
        {
            str(item)
            for item in [
                *(managed_volc.get("models") or []),
                managed_volc.get("default_model"),
            ]
            if item
        }
        if managed_volc is not None
        else None
    )
    out = []
    for m in VIDEO_MODELS:
        if managed_volc_models is not None and m["id"] not in managed_volc_models:
            continue
        row = dict(m)
        row["is_default"] = default_provider == "volcengine" and row["id"] == default
        out.append(row)
    if default_provider == "volcengine" and default and not any(r["id"] == default for r in out):
        out.insert(
            0,
            {
                "id": default,
                "label": default,
                "family": "custom",
                "tier": "env",
                "best_for": "环境变量默认",
                "is_default": True,
                "provider": "volcengine",
                "duration_min": 4,
                "duration_max": 15,
                "supports_reference_images": True,
                "max_reference_images": 1,
            },
        )
    s = get_settings()
    minimax_model = (
        effective_config("minimax", "video").get("default_model") or s.minimax_video_model
    )
    if _channel_configured("minimax", kind="video"):
        minimax_spec = next(
            (item for item in MINIMAX_VIDEO_MODELS if item["id"] == minimax_model),
            {},
        )
        out.append(
            {
                **minimax_spec,
                "id": minimax_model,
                "label": minimax_spec.get("label") or "MiniMax Hailuo",
                "family": minimax_spec.get("family") or "hailuo",
                "tier": minimax_spec.get("tier") or "channel",
                "best_for": minimax_spec.get("best_for") or "MiniMax 图生视频",
                "provider": "minimax",
                "is_default": (default_provider == "minimax" and minimax_model == default),
                "duration_min": minimax_spec.get("duration_min", 6),
                "duration_max": minimax_spec.get("duration_max", 10),
                "duration_options": minimax_spec.get("duration_options", [6, 10]),
                "resolutions": minimax_spec.get("resolutions", ["768P", "1080P"]),
                "resolution_duration_options": minimax_spec.get(
                    "resolution_duration_options",
                    {"768P": [6, 10], "1080P": [6]},
                ),
                "aspect_ratios": minimax_spec.get("aspect_ratios", []),
                "modes": minimax_spec.get("modes", ["first_frame"]),
                "supports_reference_images": minimax_spec.get("supports_reference_images", True),
                "max_reference_images": minimax_spec.get("max_reference_images", 1),
            }
        )
        minimax_config = effective_config("minimax", "video")
        for custom_model in minimax_config.get("models") or []:
            if not any(
                row["id"] == custom_model and row.get("provider") == "minimax" for row in out
            ):
                spec = next(
                    (item for item in MINIMAX_VIDEO_MODELS if item["id"] == custom_model),
                    {},
                )
                out.append(
                    {
                        **spec,
                        "id": custom_model,
                        "label": spec.get("label") or custom_model,
                        "family": spec.get("family") or "hailuo",
                        "tier": spec.get("tier") or "channel",
                        "best_for": spec.get("best_for") or "MiniMax 管理员配置",
                        "provider": "minimax",
                        "is_default": (default_provider == "minimax" and custom_model == default),
                        "duration_min": spec.get("duration_min", 6),
                        "duration_max": spec.get("duration_max", 10),
                        "duration_options": spec.get("duration_options", [6, 10]),
                        "resolutions": spec.get("resolutions", ["768P", "1080P"]),
                        "resolution_duration_options": spec.get(
                            "resolution_duration_options",
                            {"768P": [6, 10], "1080P": [6]},
                        ),
                        "aspect_ratios": spec.get("aspect_ratios", []),
                        "modes": spec.get("modes", ["first_frame"]),
                        "supports_reference_images": spec.get("supports_reference_images", True),
                        "max_reference_images": spec.get("max_reference_images", 1),
                    }
                )
    tencent_config = effective_config("tencent", "video")
    if _channel_configured("tencent", kind="video"):
        tencent_models = list(tencent_config.get("models") or [])
        if (
            tencent_config.get("default_model")
            and tencent_config["default_model"] not in tencent_models
        ):
            tencent_models.insert(0, tencent_config["default_model"])
        for model in tencent_models:
            spec = next(
                (item for item in TENCENT_VIDEO_MODELS if item["id"] == model),
                {},
            )
            out.append(
                {
                    **spec,
                    "id": model,
                    "label": spec.get("label") or model,
                    "family": spec.get("family") or "custom",
                    "tier": spec.get("tier") or "channel",
                    "best_for": spec.get("best_for") or "腾讯云管理员配置",
                    "provider": "tencent",
                    "is_default": default_provider == "tencent" and model == default,
                    "duration_min": spec.get("duration_min", 3),
                    "duration_max": spec.get("duration_max", 15),
                    "resolutions": spec.get("resolutions", ["720P", "1080P"]),
                    "modes": spec.get("modes", ["first_frame"]),
                    "supports_reference_images": True,
                    "max_reference_images": spec.get("max_reference_images", 1),
                }
            )
    apimart_config = effective_config("apimart", "video")
    if _channel_configured("apimart", kind="video"):
        apimart_models = list(apimart_config.get("models") or [])
        if (
            apimart_config.get("default_model")
            and apimart_config["default_model"] not in apimart_models
        ):
            apimart_models.insert(0, apimart_config["default_model"])
        for model in apimart_models:
            spec = next(
                (item for item in APIMART_VIDEO_MODELS if item["id"] == model),
                {},
            )
            out.append(
                {
                    **spec,
                    "id": model,
                    "label": spec.get("label") or model,
                    "family": spec.get("family") or "custom",
                    "tier": spec.get("tier") or "channel",
                    "best_for": spec.get("best_for") or "APIMart 管理员配置",
                    "provider": "apimart",
                    "is_default": default_provider == "apimart" and model == default,
                    "supports_reference_images": spec.get("supports_reference_images", True),
                    "max_reference_images": spec.get("max_reference_images", 9),
                }
            )
    volc_config = effective_config("volcengine", "video")
    volc_models = list(volc_config.get("models") or [])
    if volc_config.get("default_model") and volc_config["default_model"] not in volc_models:
        volc_models.insert(0, volc_config["default_model"])
    for custom_model in volc_models:
        if not any(row["id"] == custom_model for row in out):
            out.append(
                {
                    "id": custom_model,
                    "label": custom_model,
                    "family": "custom",
                    "tier": "channel",
                    "best_for": "火山方舟管理员配置",
                    "provider": "volcengine",
                    "is_default": (default_provider == "volcengine" and custom_model == default),
                    "duration_min": 4,
                    "duration_max": 15,
                    "resolutions": ["720p", "1080p"],
                    "modes": ["first_frame", "last_frame", "reference"],
                    "supports_reference_images": True,
                    "max_reference_images": 9,
                }
            )
    return out


def list_llm_channels() -> list[dict[str, Any]]:
    """Return every configured LLM channel and its selectable model ids."""

    s = get_settings()
    llm_channels: list[dict[str, Any]] = []
    for item in LLM_CHANNELS:
        channel = dict(item)
        config = effective_config(str(item["id"]), "llm")
        base_url = config.get("base_url", "")
        model = str(config.get("default_model") or "").strip()
        models: list[str] = []
        for configured_model in [model, *(config.get("models") or [])]:
            model_id = str(configured_model or "").strip()
            if model_id and model_id not in models:
                models.append(model_id)
        channel["base_url"] = base_url
        channel["model"] = model
        channel["models"] = models
        channel["configured"] = bool(config.get("configured"))
        channel["available"] = provider_available(str(item["id"]), "llm")
        channel["is_default"] = item["id"] == get_default_provider("llm", s.llm_provider)
        # Metadata only: never expose API keys to the dashboard.
        if channel["available"]:
            llm_channels.append(channel)
    return llm_channels


def validate_llm_selection(
    provider: str | None,
    model: str | None,
) -> tuple[str | None, str | None]:
    """Validate an Agent override against the effective public LLM catalog."""

    selected_provider = str(provider or "").strip().lower()
    selected_model = str(model or "").strip()
    if not selected_provider and not selected_model:
        return None, None
    if not selected_provider or not selected_model:
        raise ValueError("Agent 模型渠道和模型必须同时选择")
    channel = next(
        (item for item in list_llm_channels() if item["id"] == selected_provider),
        None,
    )
    if channel is None:
        raise ValueError("所选 Agent 模型渠道未配置或不可用")
    if selected_model not in channel["models"]:
        raise ValueError("所选 Agent 模型不在当前渠道的已配置模型中")
    return selected_provider, selected_model


def catalog_payload() -> dict[str, Any]:
    s = get_settings()
    llm_channels = list_llm_channels()
    configured_default_provider = get_default_provider("llm", s.llm_provider)
    default_channel = next(
        (item for item in llm_channels if item["id"] == configured_default_provider),
        llm_channels[0] if llm_channels else None,
    )
    default_llm_provider = str(default_channel["id"]) if default_channel else ""
    default_llm_model = str(default_channel.get("model") or "") if default_channel else ""
    image_models = [
        item
        for item in list_image_models()
        if provider_available(str(item.get("provider") or "volcengine"), "image")
    ]
    video_models = [
        item
        for item in list_video_models()
        if provider_available(str(item.get("provider") or "volcengine"), "video")
    ]
    return {
        "llm": {
            "channels": llm_channels,
            "default_provider": default_llm_provider,
            "default_model": default_llm_model,
        },
        "image_models": image_models,
        "video_models": video_models,
        "image_channels": list_image_channels(),
        "video_channels": list_video_channels(),
        "processing_channels": list_processing_channels(),
        "defaults": {
            "image_model": effective_config(
                get_default_provider("image", s.image_provider), "image"
            ).get("default_model")
            or s.volc_image_model,
            "video_model": effective_config(
                get_default_provider("video", s.video_provider), "video"
            ).get("default_model")
            or s.volc_video_model,
        },
    }


def _channel_configured(provider: str, *, kind: Kind) -> bool:
    return provider_available(provider, kind)


def _list_media_channels(kind: Kind) -> list[dict[str, Any]]:
    return [
        {
            **item,
            "configured": _channel_configured(provider, kind=kind),
            "available": True,
        }
        for provider, item in MEDIA_CHANNELS[kind].items()
        if _channel_configured(provider, kind=kind)
    ]


def list_image_channels() -> list[dict[str, Any]]:
    return _list_media_channels("image")


def list_video_channels() -> list[dict[str, Any]]:
    return _list_media_channels("video")


def list_processing_channels() -> list[dict[str, Any]]:
    """Return secret-free local and RunningHub processing capabilities."""

    from boombuble.media.runninghub import has_processing_workflow

    runninghub = effective_config("runninghub", "processing")
    workflow_config = dict(runninghub.get("config") or {})
    capabilities = [
        kind for kind in PROCESSING_KINDS if has_processing_workflow(workflow_config, kind)
    ]
    runninghub_available = provider_available("runninghub", "processing")
    return [
        {
            "id": "local",
            "label": "本地处理",
            "protocol": "in_process",
            "capabilities": list(PROCESSING_KINDS),
            "configured": True,
            "available": True,
        },
        {
            "id": "runninghub",
            "label": "RunningHub",
            "protocol": "runninghub_workflow",
            "capabilities": capabilities,
            "configured": bool(runninghub.get("configured")),
            "available": bool(runninghub_available and capabilities),
        },
    ]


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
