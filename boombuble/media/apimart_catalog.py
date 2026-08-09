"""APIMart models curated from the public documentation.

APIMart does not expose an OpenAI-compatible ``GET /models`` endpoint. Keep
the small selectable catalog here so admin settings and the canvas use the
same documented identifiers without probing a route that does not exist.
"""

from __future__ import annotations

APIMART_DOCUMENTED_MODELS: dict[str, tuple[str, ...]] = {
    "llm": (
        "gpt-5",
        "gpt-4o",
    ),
    "image": (
        "gpt-image-2",
        "gemini-3.1-flash-image-preview",
        "gemini-3.1-flash-image-preview-official",
        "gemini-3-pro-image-preview",
        "gemini-3-pro-image-preview-official",
        "gemini-2.5-flash-image-preview",
        "gemini-2.5-flash-image-preview-official",
        "gpt-4o-image",
    ),
    "video": (
        "doubao-seedance-2.0",
        "sora-2",
    ),
}


def apimart_documented_models(capability: str) -> list[str]:
    """Return a copy of the documented model ids for one capability."""

    return list(APIMART_DOCUMENTED_MODELS.get(capability, ()))
