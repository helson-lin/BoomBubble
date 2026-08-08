"""Deterministic media-processing primitives for professional canvas nodes.

These operations deliberately run locally.  They provide dependable editing
building blocks without pretending that interpolation, blurred expansion, or
mask repair are generative AI features.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat


def remove_background(image_bytes: bytes, *, threshold: int = 36) -> bytes:
    """Estimate a flat background from the four corners and make it transparent."""

    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    corners = Image.new("RGB", (4, 1))
    sample = [
        image.getpixel((0, 0))[:3],
        image.getpixel((image.width - 1, 0))[:3],
        image.getpixel((0, image.height - 1))[:3],
        image.getpixel((image.width - 1, image.height - 1))[:3],
    ]
    for index, color in enumerate(sample):
        corners.putpixel((index, 0), color)
    background = tuple(int(value) for value in ImageStat.Stat(corners).mean)
    flat = Image.new("RGB", image.size, background)
    distance = ImageChops.difference(image.convert("RGB"), flat).convert("L")
    cutoff = max(1, min(254, int(threshold)))
    alpha = distance.point(
        lambda value: (
            0 if value <= cutoff else min(255, int((value - cutoff) * 255 / max(1, 255 - cutoff)))
        )
    ).filter(ImageFilter.GaussianBlur(radius=1.2))
    image.putalpha(alpha)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def expand_image(image_bytes: bytes, *, pixels: int = 256, mode: str = "blur") -> bytes:
    """Expand the canvas using a blurred or solid local background."""

    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    padding = max(8, min(2048, int(pixels)))
    size = (image.width + padding * 2, image.height + padding * 2)
    if mode == "transparent":
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    else:
        background = image.convert("RGB").resize(size, Image.Resampling.LANCZOS)
        background = background.filter(ImageFilter.GaussianBlur(radius=max(8, padding / 5)))
        canvas = background.convert("RGBA")
    canvas.alpha_composite(image, (padding, padding))
    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    return out.getvalue()


def upscale_image(image_bytes: bytes, *, factor: int = 2) -> bytes:
    """High-quality deterministic resize using Pillow's Lanczos filter."""

    scale = 4 if int(factor) >= 4 else 2
    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    image = image.resize((image.width * scale, image.height * scale), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def repair_masked_area(image_bytes: bytes, mask_bytes: bytes, *, radius: int = 24) -> bytes:
    """Repair a masked area with a softened neighbourhood approximation."""

    with Image.open(io.BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    with Image.open(io.BytesIO(mask_bytes)) as mask_source:
        mask = ImageOps.exif_transpose(mask_source).convert("L").resize(image.size)
    mask = ImageOps.autocontrast(mask).filter(ImageFilter.GaussianBlur(radius=2))
    fill = image.filter(ImageFilter.GaussianBlur(radius=max(3, min(96, int(radius)))))
    repaired = Image.composite(fill, image, mask)
    out = io.BytesIO()
    repaired.save(out, format="PNG", optimize=True)
    return out.getvalue()


def subtitle_text_to_srt(text: str, *, duration_sec: float | None = None) -> str:
    """Turn newline-delimited copy into an evenly timed SRT document."""

    lines = [line.strip() for line in text.replace("\r", "").split("\n") if line.strip()]
    if not lines:
        raise ValueError("字幕内容为空，请输入字幕文案或连接文本节点")
    duration = max(float(duration_sec or max(3, len(lines) * 2.5)), len(lines) * 0.8)
    span = duration / len(lines)

    def stamp(seconds: float) -> str:
        millis = max(0, round(seconds * 1000))
        hours, remainder = divmod(millis, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        secs, ms = divmod(remainder, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    blocks = [
        f"{index + 1}\n{stamp(index * span)} --> {stamp((index + 1) * span)}\n{line}"
        for index, line in enumerate(lines)
    ]
    return "\n\n".join(blocks) + "\n"


def timeline_document(
    *,
    clips: list[str],
    clip_sources: list[dict[str, Any]] | None = None,
    voice: str | None,
    bgm: str | None,
    subtitle: str | None,
    options: dict[str, Any],
    actual_engine: str | None = None,
) -> dict[str, Any]:
    """Return the durable edit-decision document saved beside a final render."""

    edits = options.get("clip_edits") if isinstance(options.get("clip_edits"), dict) else {}
    sources = clip_sources or []
    clip_documents: list[dict[str, Any]] = []
    for index, uri in enumerate(clips):
        source = sources[index] if index < len(sources) else {}
        node_id = str(source.get("node_id") or "")
        segment = source.get("timeline_segment")
        clip_documents.append(
            {
                "uri": uri,
                "order": index,
                "node_id": node_id or None,
                "segment_id": source.get("segment_id"),
                "edit": dict(segment)
                if isinstance(segment, dict)
                else dict(edits.get(node_id) or {})
                if node_id
                else {},
            }
        )
    return {
        "version": 3,
        "clips": clip_documents,
        "voice": {"uri": voice} if voice else None,
        "bgm": {"uri": bgm, "volume": float(options.get("bgm_volume", 0.2))} if bgm else None,
        "subtitle": {"uri": subtitle, "burned_in": bool(options.get("burn_subtitles", True))}
        if subtitle
        else None,
        "target_duration_sec": options.get("target_duration_sec"),
        "render": {
            "requested_engine": options.get("render_engine", "ffmpeg"),
            "actual_engine": actual_engine or options.get("render_engine", "ffmpeg"),
            "fps": options.get("fps", 30),
            "quality": options.get("quality", "standard"),
            "transition_seconds": options.get("transition_seconds", 0),
        },
    }


def suffix_for_uri(uri: str, default: str) -> str:
    suffix = Path(uri.split("?", 1)[0]).suffix.lower()
    return suffix if suffix and len(suffix) <= 8 else default
