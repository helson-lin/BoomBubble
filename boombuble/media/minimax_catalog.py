"""MiniMax models curated from the official model overview.

MiniMax does not publish a model-list endpoint for these capabilities. Keep
the selectable identifiers here so admin settings can sync a stable local
snapshot instead of probing ``GET /models``. Current models are listed before
historical models, matching the order in the official documentation.

Source: https://platform.minimaxi.com/docs/guides/models-intro
"""

from __future__ import annotations

MINIMAX_DOCUMENTED_MODELS: dict[str, tuple[str, ...]] = {
    "llm": (
        "MiniMax-M3",
        "MiniMax-M2.7",
        "MiniMax-M2.7-highspeed",
        "MiniMax-M2.5",
        "MiniMax-M2.5-highspeed",
        "MiniMax-M2.1",
        "MiniMax-M2.1-highspeed",
        "MiniMax-M2",
    ),
    "image": (
        "image-01",
        "image-01-live",
    ),
    "video": (
        "MiniMax-H3",
        "MiniMax-Hailuo-2.3",
        "MiniMax-Hailuo-2.3-Fast",
        "MiniMax-Hailuo-02",
    ),
    "tts": (
        "speech-2.6-hd",
        "speech-2.6-turbo",
        "speech-02-hd",
        "speech-02-turbo",
        "speech-01-hd",
        "speech-01-turbo",
    ),
}


def minimax_documented_models(capability: str) -> list[str]:
    """Return a copy of the documented model ids for one capability."""

    return list(MINIMAX_DOCUMENTED_MODELS.get(capability, ()))
