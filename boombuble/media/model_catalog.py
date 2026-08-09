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
        "resolutions": ["720P", "1080P", "4K"],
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
        "duration_max": 6,
        "resolutions": ["768P", "1080P"],
        "modes": ["first_frame"],
        "supports_reference_images": True,
        "max_reference_images": 1,
    },
    {
        "id": "vidu-video-q3",
        "label": "Vidu Video Q3",
        "family": "vidu",
        "tier": "reference",
        "best_for": "多主体参考与最长 16 秒音画视频",
        "provider": "tencent",
        "duration_min": 3,
        "duration_max": 16,
        "resolutions": ["540P", "720P", "1080P"],
        "modes": ["reference"],
        "supports_reference_images": True,
        "max_reference_images": 7,
    },
]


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
        row["is_default"] = (
            default_provider == "volcengine" and row["id"] == default
        )
        out.append(row)
    # Ensure env default appears even if not in curated list
    if (
        default_provider == "volcengine"
        and default
        and not any(r["id"] == default for r in out)
    ):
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
    ):
        model = effective_config(provider, "image").get("default_model") or fallback_model
        if (
            model
            and _channel_configured(provider, kind="image")
            and not any(
                row["id"] == model and row.get("provider") == provider for row in out
            )
        ):
            spec = next(
                (item for item in TENCENT_IMAGE_MODELS if item["id"] == model),
                {},
            )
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
                        provider in {"volcengine", "tencent", "newapi"},
                    ),
                    "max_reference_images": spec.get("max_reference_images", 1),
                }
            )
        configured = effective_config(provider, "image")
        for custom_model in configured.get("models") or []:
            if not any(
                row["id"] == custom_model and row.get("provider") == provider
                for row in out
            ):
                spec = next(
                    (
                        item
                        for item in TENCENT_IMAGE_MODELS
                        if item["id"] == custom_model
                    ),
                    {},
                )
                out.append(
                    {
                        **spec,
                        "id": custom_model,
                        "label": spec.get("label") or custom_model,
                        "family": spec.get("family") or "custom",
                        "tier": spec.get("tier") or "channel",
                        "best_for": spec.get("best_for")
                        or f"{label or provider} 管理员配置",
                        "provider": provider,
                        "is_default": (
                            provider == default_provider and custom_model == default
                        ),
                        "supports_reference_images": spec.get(
                            "supports_reference_images",
                            provider in {"volcengine", "tencent", "newapi"},
                        ),
                        "max_reference_images": spec.get("max_reference_images", 1),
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
                    "is_default": (
                        default_provider == "volcengine" and custom_model == default
                    ),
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
        row["is_default"] = (
            default_provider == "volcengine" and row["id"] == default
        )
        out.append(row)
    if (
        default_provider == "volcengine"
        and default
        and not any(r["id"] == default for r in out)
    ):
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
        effective_config("minimax", "video").get("default_model")
        or s.minimax_video_model
    )
    if _channel_configured("minimax", kind="video"):
        out.append(
            {
                "id": minimax_model,
                "label": "MiniMax Hailuo",
                "family": "hailuo",
                "tier": "channel",
                "best_for": "MiniMax 图生视频",
                "provider": "minimax",
                "is_default": (
                    default_provider == "minimax" and minimax_model == default
                ),
                "duration_min": 6,
                "duration_max": 10,
                "resolutions": ["768P", "1080P"],
                "modes": ["first_frame"],
                "supports_reference_images": True,
                "max_reference_images": 1,
            }
        )
        minimax_config = effective_config("minimax", "video")
        for custom_model in minimax_config.get("models") or []:
            if not any(
                row["id"] == custom_model and row.get("provider") == "minimax"
                for row in out
            ):
                out.append(
                    {
                        "id": custom_model,
                        "label": custom_model,
                        "family": "hailuo",
                        "tier": "channel",
                        "best_for": "MiniMax 管理员配置",
                        "provider": "minimax",
                        "is_default": (
                            default_provider == "minimax" and custom_model == default
                        ),
                        "duration_min": 6,
                        "duration_max": 10,
                        "resolutions": ["768P", "1080P"],
                        "modes": ["first_frame"],
                        "supports_reference_images": True,
                        "max_reference_images": 1,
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
                    "is_default": (
                        default_provider == "volcengine" and custom_model == default
                    ),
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
    default_llm_model = (
        str(default_channel.get("model") or "") if default_channel else ""
    )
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
        kind
        for kind in PROCESSING_KINDS
        if has_processing_workflow(workflow_config, kind)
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
