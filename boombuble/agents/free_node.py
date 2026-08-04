"""Free-canvas single-node runners: gen_image / gen_video with parent media as inputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.compose import ken_burns_from_image
from boombuble.media.download import download_bytes
from boombuble.media.factory import get_image_client, get_video_client
from boombuble.media.product_images import fit_product_to_portrait, parse_size
from boombuble.pipeline_options import resolve_image_model, resolve_video_model
from boombuble.schemas.enums import ArtifactType
from boombuble.storage import get_storage

log = get_logger(__name__)

# Common aspect → Seedream pixel size (Ark image API)
_ASPECT_TO_SIZE: dict[str, str] = {
    "9:16": "1440x2560",
    "16:9": "2560x1440",
    "1:1": "2048x2048",
    "3:4": "1728x2304",
    "4:3": "2304x1728",
    "2:3": "1536x2304",
    "3:2": "2304x1536",
}


def _resolve_image_size(
    *,
    image_size: str | None,
    aspect_ratio: str | None,
    default: str,
) -> str:
    if image_size and "x" in image_size.lower():
        return image_size.strip()
    if aspect_ratio:
        key = aspect_ratio.strip().replace("：", ":")
        if key in _ASPECT_TO_SIZE:
            return _ASPECT_TO_SIZE[key]
    return default


async def _load_parent_image_bytes(
    parent_uris: list[str],
) -> list[tuple[bytes, str | None]]:
    """Resolve parent image URIs (file:// or http) to bytes + optional public URL."""
    storage = get_storage()
    out: list[tuple[bytes, str | None]] = []
    for uri in parent_uris:
        if not uri:
            continue
        public: str | None = None
        if uri.startswith("http"):
            public = uri
            try:
                data = await download_bytes(uri, timeout=120.0, retries=2)
                out.append((data, public))
            except Exception as exc:  # noqa: BLE001
                log.warning("parent_image_download_failed", uri=uri[:80], error=repr(exc))
            continue
        path = storage.resolve_local_path(uri)
        if path and path.is_file():
            out.append((path.read_bytes(), None))
    return out


async def run_gen_image(
    *,
    job_id: str,
    version: int,
    node_id: str,
    prompt: str,
    parent_uris: list[str],
    product_brief: dict[str, Any],
    image_model: str | None = None,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    model = image_model or resolve_image_model(product_brief=product_brief)
    parents = await _load_parent_image_bytes(parent_uris)
    client = get_image_client()
    storage = get_storage()
    size = _resolve_image_size(
        image_size=image_size,
        aspect_ratio=aspect_ratio,
        default=settings.volc_image_size,
    )
    size_w, size_h = parse_size(size)

    # Build ref for i2i
    image_arg: str | list[str] | None = None
    if parents:
        # Use data URI of first parent(s)
        import base64

        refs: list[str] = []
        for data, public in parents[:4]:
            if public:
                refs.append(public)
            else:
                b64 = base64.b64encode(data).decode("ascii")
                refs.append(f"data:image/jpeg;base64,{b64}")
        image_arg = refs[0] if len(refs) == 1 else refs

    text = (prompt or "").strip() or "电商商品竖屏展示，9:16，主体清晰，无水印"
    if image_arg:
        text = (
            "【产品一致性】以参考图为同一商品，仅调整构图/背景/光影，禁止改外形。\n"
            + text
        )

    result = await client.generate(
        text,
        size=size,
        n=1,
        watermark=False,
        response_format="url",
        image=image_arg,
        model=model,
    )
    remote_url = result.urls[0] if result.urls else None
    if remote_url:
        image_bytes = await download_bytes(remote_url, timeout=180.0, retries=3)
    elif result.b64_list:
        import base64

        image_bytes = base64.b64decode(result.b64_list[0])
    else:
        raise RuntimeError("gen_image empty result")

    # Fit to target canvas only when portrait-ish (avoid squashing landscape)
    if size_h >= size_w:
        try:
            image_bytes = fit_product_to_portrait(
                image_bytes, width=size_w, height=size_h
            )
        except Exception:  # noqa: BLE001
            pass

    # Unique path per run — never overwrite another node's file
    import uuid as _uuid

    run_token = _uuid.uuid4().hex[:12]
    rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.jpg"
    uri = await storage.put_bytes(rel, image_bytes, content_type="image/jpeg")
    item = {
        "node_id": node_id,
        "kind": "gen_image",
        "prompt": text,
        "local_uri": uri,
        "remote_url": remote_url,
        "model": result.model or model,
        "parent_uris": parent_uris,
        "size": size,
        "aspect_ratio": aspect_ratio,
    }
    art = _artifact(
        ArtifactType.COVER.value,
        uri,
        summary=f"自由画布生图 · {node_id}",
        preview={
            "node_id": node_id,
            "kind": "gen_image",
            "prompt": text,
            "remote_url": remote_url,
            "model": item["model"],
            "size": size,
            "aspect_ratio": aspect_ratio,
        },
    )
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "gen_image",
        "image": item,
        "images": [item],
        "artifacts": [art],
        "message": f"生图完成 · {model} · {size}",
    }


async def run_gen_video(
    *,
    job_id: str,
    version: int,
    node_id: str,
    prompt: str,
    parent_uris: list[str],
    product_brief: dict[str, Any],
    video_model: str | None = None,
    duration_sec: int | None = None,
    aspect_ratio: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    model = video_model or resolve_video_model(product_brief=product_brief)
    text = (prompt or "").strip() or "电商竖屏短视频，商品主体清晰，缓慢推进，无字幕水印"
    parents = await _load_parent_image_bytes(parent_uris)
    if not parents:
        raise RuntimeError("gen_video 需要上游生图节点输出作为参考图（请先连线生图节点并运行）")

    # Prefer public URL for Seedance
    image_url: str | None = None
    local_bytes: bytes | None = None
    for data, public in parents:
        local_bytes = data
        if public and public.startswith("http"):
            image_url = public
            break

    storage = get_storage()
    ratio = (aspect_ratio or settings.volc_video_ratio or "9:16").strip().replace(
        "：", ":"
    )
    dur = int(duration_sec or settings.volc_video_duration_sec)
    dur = max(4, min(15, dur))

    artifacts: list[dict[str, Any]] = []
    clips: list[dict[str, Any]] = []

    if image_url:
        client = get_video_client()
        result = await client.generate_i2v(
            image_url=image_url,
            prompt=text,
            duration=dur,
            ratio=ratio,
            resolution=settings.volc_video_resolution,
            generate_audio=True,
            model=model,
        )
        if not result.video_url:
            raise RuntimeError("video task no url")
        video_bytes = await download_bytes(result.video_url, timeout=180.0)
        import uuid as _uuid

        run_token = _uuid.uuid4().hex[:12]
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.mp4"
        uri = await storage.put_bytes(rel, video_bytes, content_type="video/mp4")
        clip = {
            "node_id": node_id,
            "kind": "gen_video",
            "prompt": text,
            "local_uri": uri,
            "remote_url": result.video_url,
            "image_url": image_url,
            "model": result.model or model,
            "duration_sec": dur,
            "aspect_ratio": ratio,
            "method": "seedance_i2v",
        }
        clips.append(clip)
        artifacts.append(
            _artifact(
                ArtifactType.VIDEO.value,
                uri,
                summary=f"自由画布视频 · {node_id}",
                preview={
                    "node_id": node_id,
                    "kind": "gen_video",
                    "prompt": text,
                    "model": clip["model"],
                    "method": "seedance_i2v",
                    "aspect_ratio": ratio,
                    "duration_sec": dur,
                },
            )
        )
        return {
            "ok": True,
            "node_id": node_id,
            "kind": "gen_video",
            "clips": clips,
            "primary_video_uri": uri,
            "artifacts": artifacts,
            "message": f"视频完成 · {model} · {ratio} · {dur}s",
        }

    # Fallback: Ken Burns from local still (no public URL for Seedance)
    if not local_bytes:
        raise RuntimeError("no parent image bytes for video")
    import tempfile

    tmp_dir = Path(tempfile.mkdtemp(prefix="bb_free_"))
    img_path = tmp_dir / "src.jpg"
    img_path.write_bytes(local_bytes)
    out_path = tmp_dir / "out.mp4"
    await ken_burns_from_image(img_path, out_path, duration_sec=float(dur))
    import uuid as _uuid

    run_token = _uuid.uuid4().hex[:12]
    rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.mp4"
    uri = await storage.put_bytes(
        rel, out_path.read_bytes(), content_type="video/mp4"
    )
    clip = {
        "node_id": node_id,
        "kind": "gen_video",
        "prompt": text,
        "local_uri": uri,
        "method": "ken_burns",
        "model": "ffmpeg_ken_burns",
        "duration_sec": dur,
        "note": "parent image had no public URL; used Ken Burns",
    }
    clips.append(clip)
    artifacts.append(
        _artifact(
            ArtifactType.VIDEO.value,
            uri,
            summary=f"自由画布视频(Ken Burns) · {node_id}",
            preview={
                "node_id": node_id,
                "kind": "gen_video",
                "prompt": text,
                "method": "ken_burns",
            },
        )
    )
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "gen_video",
        "clips": clips,
        "primary_video_uri": uri,
        "artifacts": artifacts,
        "message": "视频完成 · Ken Burns（上游无公网图 URL）",
    }
