"""APIMart models curated from the public documentation.

APIMart does not expose an OpenAI-compatible ``GET /models`` endpoint. Keep
the selectable catalog here so admin settings and the canvas use the same
documented identifiers without probing a route that does not exist.

This snapshot follows APIMart's public generation documentation. Models that
only support a specialised workflow (for example video editing, motion
control, or regeneration) are deliberately excluded from the ordinary image
and video generation pickers.
"""

from __future__ import annotations

APIMART_DOCUMENTED_MODELS: dict[str, tuple[str, ...]] = {
    "llm": (
        "gpt-5",
        "gpt-4o",
    ),
    "image": (
        "flux-2-flex",
        "flux-2-max",
        "flux-2-pro",
        "flux-kontext-max",
        "flux-kontext-pro",
        "gpt-image-2",
        "gpt-image-2-official",
        "gpt-image-1-official",
        "gpt-image-1.5-official",
        "gemini-3.1-flash-image-preview",
        "gemini-3.1-flash-image-preview-official",
        "gemini-3.1-flash-lite-image",
        "gemini-3-pro-image-preview",
        "gemini-3-pro-image-preview-official",
        "gemini-2.5-flash-image-preview",
        "gemini-2.5-flash-image-preview-official",
        "grok-imagine-1.5-apimart",
        "imagen-4.0-apimart",
        "qwen-image-3.0",
        "qwen-image-3.0-pro",
        "qwen-image-2.0",
        "qwen-image-2.0-pro",
        "doubao-seedance-4-5",
        "doubao-seedance-4-0",
        "doubao-seedream-5-0-pro",
        "doubao-seedream-5-0-lite",
        "wan2.7-image",
        "wan2.7-image-pro",
        "z-image-turbo",
    ),
    "video": (
        "doubao-seedance-1-0-pro-fast",
        "doubao-seedance-1-0-pro-quality",
        "doubao-seedance-1-5-pro",
        "doubao-seedance-2.0",
        "doubao-seedance-2.0-fast",
        "doubao-seedance-2.5",
        "flux-3-video",
        "gemini-omni-flash-preview",
        "grok-imagine-1.5-video-apimart",
        "happyhorse-1.0",
        "happyhorse-1.1",
        "kling-3.0-turbo",
        "kling-v2-6",
        "kling-v3-omni",
        "kling-v3",
        "kling-video-o1",
        "MiniMax-H3",
        "MiniMax-Hailuo-2.3",
        "MiniMax-Hailuo-02",
        "Omni-Flash-Ext",
        "pixverse-v6",
        "skyreels-v4-fast",
        "skyreels-v4-std",
        "sora-2",
        "sora-2-pro",
        "veo3.1-fast",
        "veo3.1-fast-official",
        "veo3.1-quality-official",
        "viduq3-pro",
        "viduq3",
        "viduq3-mix",
        "wan2.5-preview",
        "wan2.6",
        "wan2.6-i2v-flash",
        "wan2.7-r2v",
        "wan2.7",
    ),
}


def apimart_documented_models(capability: str) -> list[str]:
    """Return a copy of the documented model ids for one capability."""

    return list(APIMART_DOCUMENTED_MODELS.get(capability, ()))
