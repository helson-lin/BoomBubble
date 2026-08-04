"""Resolve product reference images for Seedream i2i / identity-lock frames."""

from __future__ import annotations

import base64
import io
import mimetypes
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from boombuble.logging_setup import get_logger
from boombuble.media.download import download_bytes

log = get_logger(__name__)

# Seedream accepts data URI base64; keep payload reasonable.
_MAX_REF_BYTES = 8 * 1024 * 1024
_ASSET_REF_RE = re.compile(r"^p(\d+)$", re.IGNORECASE)


def _guess_mime(path_or_url: str, data: bytes | None = None) -> str:
    if data and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data and data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    mime, _ = mimetypes.guess_type(path_or_url)
    if mime and mime.startswith("image/"):
        return mime
    return "image/jpeg"


def _to_data_uri(data: bytes, mime: str) -> str:
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


async def load_image_bytes(ref: str) -> bytes | None:
    """Load image bytes from http(s) / file:// / local path."""
    ref = (ref or "").strip()
    if not ref:
        return None

    try:
        if ref.startswith("data:image/") and ";base64," in ref:
            _, b64 = ref.split(";base64,", 1)
            return base64.b64decode(b64)

        if ref.startswith("http://") or ref.startswith("https://"):
            return await download_bytes(ref, timeout=60.0, retries=2)

        path: Path
        if ref.startswith("file://"):
            parsed = urlparse(ref)
            path = Path(unquote(parsed.path))
        else:
            path = Path(ref).expanduser()

        if not path.is_file():
            log.warning("product_image_missing", ref=ref[:160])
            return None
        data = path.read_bytes()
        if not data or len(data) > _MAX_REF_BYTES:
            log.warning(
                "product_image_invalid_size",
                ref=ref[:160],
                size=len(data) if data else 0,
            )
            return None
        return data
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "product_image_load_failed",
            ref=ref[:160],
            error=f"{type(exc).__name__}: {exc!r}",
        )
        return None


async def resolve_reference_images(
    brief: dict[str, Any],
    *,
    max_refs: int = 6,
) -> list[dict[str, Any]]:
    """Return list of refs: {index, label pN, source, data_uri, mime, bytes}.

    Order matches product brief assets.images (p1, p2, …). Multi-angle photos
    should all be listed here so storyboard asset_ref can lock the correct view.
    """
    assets = brief.get("assets") or {}
    raw_list = list(assets.get("images") or [])
    # logo only as last-resort identity ref, not as pN
    logo = assets.get("logo")

    resolved: list[dict[str, Any]] = []
    for raw in raw_list:
        if len(resolved) >= max_refs:
            break
        if not isinstance(raw, str) or not raw.strip():
            continue
        low = raw.lower()
        if low in {"p1.jpg", "p2.jpg", "p3.jpg", "placeholder"}:
            continue
        if "example.com" in low or "placeholder" in low:
            continue

        data = await load_image_bytes(raw)
        if not data:
            continue
        mime = _guess_mime(raw, data)
        idx = len(resolved)
        resolved.append(
            {
                "index": idx,
                "label": f"p{idx + 1}",
                "source": raw[:240],
                "data_uri": _to_data_uri(data, mime),
                "mime": mime,
                "bytes": data,
            }
        )

    if not resolved and logo and isinstance(logo, str):
        data = await load_image_bytes(logo)
        if data:
            mime = _guess_mime(logo, data)
            resolved.append(
                {
                    "index": 0,
                    "label": "p1",
                    "source": logo[:240],
                    "data_uri": _to_data_uri(data, mime),
                    "mime": mime,
                    "bytes": data,
                }
            )

    log.info(
        "product_refs_resolved",
        count=len(resolved),
        requested=len(raw_list),
        labels=[r["label"] for r in resolved],
    )
    return resolved


def parse_asset_ref_index(asset_ref: str | None, n_refs: int) -> int | None:
    """Map storyboard asset_ref 'p1'/'p2' → 0-based index, or None."""
    if not asset_ref or n_refs <= 0:
        return None
    s = str(asset_ref).strip().lower()
    m = _ASSET_REF_RE.match(s)
    if not m:
        # also accept "1" / "image1"
        m2 = re.search(r"(\d+)", s)
        if not m2:
            return None
        idx = int(m2.group(1)) - 1
    else:
        idx = int(m.group(1)) - 1
    if 0 <= idx < n_refs:
        return idx
    return None


def pick_refs_for_shot(
    refs: list[dict[str, Any]],
    shot_index: int,
    *,
    asset_ref: str | None = None,
    max_images: int = 4,
) -> list[str]:
    """Select data_uri list for Seedream multi-ref.

    - Primary: storyboard asset_ref (pN) if valid, else cycle by shot_index
    - Secondary: remaining multi-angle product photos (identity lock)
    """
    if not refs:
        return []
    n = len(refs)
    primary_idx = parse_asset_ref_index(asset_ref, n)
    if primary_idx is None:
        primary_idx = shot_index % n

    # Primary first, then other angles in order (wrap)
    order = [primary_idx] + [i for i in range(n) if i != primary_idx]
    # Prefer diverse angles: primary + next few
    selected = order[: max(1, min(max_images, n))]
    return [refs[i]["data_uri"] for i in selected]


def pick_primary_ref(
    refs: list[dict[str, Any]],
    shot_index: int,
    *,
    asset_ref: str | None = None,
) -> dict[str, Any] | None:
    if not refs:
        return None
    idx = parse_asset_ref_index(asset_ref, len(refs))
    if idx is None:
        idx = shot_index % len(refs)
    return refs[idx]


def fit_product_to_portrait(
    image_bytes: bytes,
    *,
    width: int = 1440,
    height: int = 2560,
    bg: tuple[int, int, int] = (245, 245, 247),
) -> bytes:
    """Letterbox product photo into 9:16 without distorting the device.

    Keeps full product visible (no aggressive crop) so multi-angle originals
    stay faithful for i2v / cover frames.
    """
    from PIL import Image

    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    iw, ih = im.size
    if iw <= 0 or ih <= 0:
        raise ValueError("invalid image size")

    scale = min(width / iw, height / ih)
    nw = max(1, int(round(iw * scale)))
    nh = max(1, int(round(ih * scale)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (width, height), bg)
    ox = (width - nw) // 2
    oy = (height - nh) // 2
    canvas.paste(resized, (ox, oy))

    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=92, optimize=True)
    return out.getvalue()


def parse_size(size: str) -> tuple[int, int]:
    """Parse '1440x2560' → (1440, 2560)."""
    try:
        w, h = size.lower().replace("*", "x").split("x", 1)
        return max(64, int(w)), max(64, int(h))
    except Exception:  # noqa: BLE001
        return 1440, 2560
