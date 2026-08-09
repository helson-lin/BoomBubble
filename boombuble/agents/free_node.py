"""Free-canvas single-node runners: gen_image / gen_video with parent media as inputs."""

from __future__ import annotations

import ipaddress
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from boombuble.agents.demo import _artifact
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.camera_control import (
    apply_camera_control,
    camera_control_from_node,
)
from boombuble.media.compose import ken_burns_from_image
from boombuble.media.download import download_bytes
from boombuble.media.factory import get_image_client, get_video_client
from boombuble.media.product_images import fit_product_to_portrait, parse_size
from boombuble.media.uri_resolver import public_url
from boombuble.media.visual_style import apply_style_lock, has_explicit_style_lock
from boombuble.pipeline_options import resolve_image_model, resolve_video_model
from boombuble.provider_config import effective_config, ensure_enabled, get_default_provider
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


def _tencent_resolution(size: str) -> str:
    """Map pixel sizes to Hunyuan's supported WxH resolution strings."""

    try:
        width, height = (int(item) for item in size.lower().split("x", 1))
    except (TypeError, ValueError):
        return "720:1280"
    candidates = {
        "1:1": (1024, 1024),
        "16:9": (1280, 720),
        "9:16": (720, 1280),
        "4:3": (1024, 768),
        "3:4": (768, 1024),
    }
    ratio = width / max(1, height)
    key = min(
        candidates,
        key=lambda item: abs(ratio - candidates[item][0] / candidates[item][1]),
    )
    return f"{candidates[key][0]}:{candidates[key][1]}"


def optional_style_lock(style_lock: str | None, product_brief: dict[str, Any]) -> str:
    """Resolve a style hint without making it a media-generation prerequisite.

    Style locking is an Agent enhancement, not a free-node validation rule.
    Legacy/default locks are ignored by ``has_explicit_style_lock`` so manual
    canvas runs remain valid when the user has not chosen a visual language.
    """

    resolved = str(style_lock or product_brief.get("style_lock") or "").strip()
    return resolved if has_explicit_style_lock(resolved) else ""


def _is_public_http_url(uri: str) -> bool:
    """Return whether an HTTP URL is safe to hand to a third-party API.

    The dashboard exposes local uploads through a same-origin media proxy.  A
    URL such as ``http://127.0.0.1:8000/api/v1/media?...`` works from this API
    process, but 127.0.0.1 means the *provider's* machine once it reaches Ark.
    Keep those URLs as bytes and send a data URI instead.
    """
    try:
        parsed = urlparse(uri)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        hostname = parsed.hostname.rstrip(".").lower()
        if hostname == "localhost" or hostname.endswith(".localhost"):
            return False
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            return not hostname.endswith(".local")
        return bool(address.is_global)
    except ValueError:
        return False


def _image_data_url(data: bytes) -> str:
    """Encode image bytes with a MIME type matching their file signature."""
    import base64

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _timeline_render_clips(
    clips: list[dict[str, Any]],
    operation_config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Expand durable timeline segments into ordered render inputs.

    A source node may appear more than once after split/duplicate operations.
    The source media remains immutable; each expanded item carries its own edit
    decision for the renderer and timeline artifact.
    """

    raw_segments = operation_config.get("timeline_segments")
    if not isinstance(raw_segments, list):
        return [dict(item) for item in clips]
    if len(raw_segments) > 500:
        raise RuntimeError("时间线片段不能超过 500 个")

    source_by_id = {str(item.get("node_id") or ""): item for item in clips}
    expanded: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw in enumerate(raw_segments):
        if not isinstance(raw, dict):
            raise RuntimeError("时间线包含无效片段，请重新打开剪辑器")
        source_node_id = str(raw.get("source_node_id") or "")
        source = source_by_id.get(source_node_id)
        if source is None:
            raise RuntimeError("时间线引用的视频已断开，请重新连接后再剪辑")
        segment_id = str(raw.get("id") or f"segment:{source_node_id}:{index}")
        if segment_id in seen_ids:
            raise RuntimeError("时间线包含重复片段，请重新打开剪辑器")
        seen_ids.add(segment_id)
        try:
            trim_start = max(0.0, float(raw.get("trim_start_sec") or 0))
            trim_end = min(86400.0, float(raw.get("trim_end_sec") or 0))
            volume = max(0.0, min(1.0, float(raw.get("volume", 1))))
        except (TypeError, ValueError) as exc:
            raise RuntimeError("时间线片段参数无效，请检查入点和出点") from exc
        if trim_end - trim_start < 0.1:
            raise RuntimeError("每个时间线片段至少保留 0.1 秒")
        segment = {
            "id": segment_id,
            "source_node_id": source_node_id,
            "trim_start_sec": trim_start,
            "trim_end_sec": trim_end,
            "volume": volume,
            "transition": "none" if raw.get("transition") == "none" else "crossfade",
        }
        expanded.append(
            {
                **source,
                "segment_id": segment_id,
                "timeline_segment": segment,
            }
        )
    if not expanded:
        raise RuntimeError("时间线至少需要保留一个视频片段")
    return expanded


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
    """Resolve parent image URIs (file:// / s3:// / http) to bytes + public URL.

    Priority: http(s) as-is → CDN URL (R2 custom domain) → local bytes → data URL.
    """
    storage = get_storage()
    out: list[tuple[bytes, str | None]] = []
    for uri in parent_uris:
        if not uri:
            continue
        public: str | None = None
        if uri.startswith("http"):
            public = uri if _is_public_http_url(uri) else None
            try:
                data = await download_bytes(uri, timeout=120.0, retries=2)
                out.append((data, public))
            except Exception as exc:  # noqa: BLE001
                log.warning("parent_image_download_failed", uri=uri[:80], error=repr(exc))
            continue
        cdn = public_url(uri)
        if cdn:
            # Public CDN URL: hand the URL straight to the model API (bytes unused).
            out.append((b"", cdn))
            continue
        path = storage.resolve_local_path(uri)
        if path and path.is_file():
            out.append((path.read_bytes(), None))
            continue
        # Object storage without a public domain: pull bytes (→ data URL).
        try:
            data = await storage.get_bytes(uri)
            out.append((data, None))
        except Exception as exc:  # noqa: BLE001
            log.warning("parent_image_storage_failed", uri=uri[:80], error=repr(exc))
    return out


async def _collect_image_results(
    generate: Callable[[int], Awaitable[Any]],
    count: int,
) -> list[Any]:
    """Fill provider batch responses until the configured count is reached."""

    requested = max(1, min(8, int(count or 1)))
    results: list[Any] = []
    produced = 0
    while produced < requested:
        result = await generate(requested - produced)
        batch_size = max(len(result.urls), len(result.b64_list))
        if batch_size < 1:
            raise RuntimeError("gen_image empty result")
        results.append(result)
        produced += batch_size
    return results


async def run_gen_image(
    *,
    job_id: str,
    version: int,
    node_id: str,
    prompt: str,
    parent_uris: list[str],
    product_brief: dict[str, Any],
    image_model: str | None = None,
    image_provider: str | None = None,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
    style_lock: str | None = None,
    camera_control: dict[str, Any] | None = None,
    variant_count: int = 1,
) -> dict[str, Any]:
    settings = get_settings()
    effective_style_lock = optional_style_lock(style_lock, product_brief)
    provider = (image_provider or "").strip().lower() or None
    if provider == "minimax" and not image_model:
        model = settings.minimax_image_model
    elif provider == "newapi" and not image_model:
        model = settings.newapi_image_model
    elif provider == "apimart" and not image_model:
        model = settings.apimart_image_model
    elif provider == "tencent" and not image_model:
        model = settings.tencent_image_model
    else:
        model = image_model or resolve_image_model(product_brief=product_brief)
    from boombuble.media.model_catalog import (
        get_image_model_spec,
        validate_image_parameters,
    )

    model_spec = get_image_model_spec(model, provider)
    documented_resolutions = [str(item) for item in (model_spec or {}).get("resolutions") or []]
    image_resolution = (
        str(image_size)
        if provider == "apimart" and str(image_size or "") in documented_resolutions
        else str((model_spec or {}).get("default_resolution") or "")
        if provider == "apimart"
        else ""
    )
    parents = await _load_parent_image_bytes(parent_uris)
    client = get_image_client(provider, model)
    storage = get_storage()
    size = _resolve_image_size(
        image_size=image_size,
        aspect_ratio=aspect_ratio,
        default=settings.volc_image_size,
    )
    api_size = (
        str(aspect_ratio).strip().replace("：", ":")
        if provider == "apimart" and aspect_ratio
        else size
    )
    size_w, size_h = parse_size(size)

    # Build ref for i2i
    image_arg: str | list[str] | None = None
    if parents:
        # Use data URI of first parent(s)
        refs: list[str] = []
        reference_limit = int(
            (model_spec or {}).get("max_reference_images") or (9 if provider == "apimart" else 4)
        )
        for data, public in parents[:reference_limit]:
            if public:
                refs.append(public)
            else:
                refs.append(_image_data_url(data))
        image_arg = refs[0] if len(refs) == 1 else refs
    if provider == "minimax":
        # MiniMax image-01 is text-to-image; reference images are not part of
        # its native image-generation contract. The UI marks this capability
        # as unsupported, but ignore ambient project references defensively.
        image_arg = None
    if provider == "tencent" and model == "hy-image-lite":
        # HY-Image-Lite is text-to-image only. Project-level references must
        # not silently change its prompt semantics or leak into another API.
        image_arg = None

    if provider == "apimart":
        reference_count = len(parents)
    elif isinstance(image_arg, list):
        reference_count = len(image_arg)
    else:
        reference_count = 1 if image_arg else 0
    constraint = validate_image_parameters(
        model_id=model,
        provider=provider,
        resolution=image_resolution or None,
        aspect_ratio=aspect_ratio,
        reference_count=reference_count,
    )
    if constraint:
        raise RuntimeError(str(constraint["message"]))

    text = (prompt or "").strip() or "电商商品竖屏展示，9:16，主体清晰，无水印"
    text = apply_style_lock(text, effective_style_lock)
    camera = camera_control_from_node(camera_control)
    text = apply_camera_control(text, camera)
    if image_arg:
        text = "【产品一致性】以参考图为同一商品，仅调整构图/背景/光影，禁止改外形。\n" + text

    count = max(1, min(8, int(variant_count or 1)))

    async def generate_batch(batch_count: int):
        if provider == "tencent":
            if model == "hy-image-v3.0":
                tencent_image_arg = image_arg
            elif isinstance(image_arg, str):
                tencent_image_arg = image_arg
            else:
                tencent_image_arg = (image_arg or [None])[0]
            return await client.generate(
                text,
                resolution=_tencent_resolution(size),
                n=batch_count,
                image=tencent_image_arg,
                model=model,
            )
        if provider == "apimart":
            return await client.generate(
                text,
                size=api_size,
                n=batch_count,
                watermark=False,
                response_format="url",
                image=image_arg,
                model=model,
                extra={"resolution": image_resolution} if image_resolution else None,
            )
        return await client.generate(
            text,
            size=size,
            n=batch_count,
            watermark=False,
            response_format="url",
            image=image_arg,
            model=model,
        )

    image_results = await _collect_image_results(generate_batch, count)

    import base64
    import uuid as _uuid

    images: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    candidates: list[tuple[str | None, str | None, str]] = []
    for result in image_results:
        total = max(len(result.urls), len(result.b64_list))
        for index in range(total):
            candidates.append(
                (
                    result.urls[index] if index < len(result.urls) else None,
                    result.b64_list[index] if index < len(result.b64_list) else None,
                    result.model or model,
                )
            )
    for index, (remote_url, b64_value, result_model) in enumerate(candidates[:count]):
        if remote_url:
            image_bytes = await download_bytes(remote_url, timeout=180.0, retries=3)
        elif b64_value:
            image_bytes = base64.b64decode(b64_value)
        else:
            continue
        if size_h >= size_w:
            try:
                image_bytes = fit_product_to_portrait(image_bytes, width=size_w, height=size_h)
            except Exception:  # noqa: BLE001
                pass
        run_token = _uuid.uuid4().hex[:12]
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.jpg"
        uri = await storage.put_bytes(rel, image_bytes, content_type="image/jpeg")
        item = {
            "id": f"{node_id}_variant_{index + 1}_{run_token}",
            "node_id": node_id,
            "kind": "gen_image",
            "prompt": text,
            "local_uri": uri,
            "remote_url": remote_url,
            "model": result_model,
            "parent_uris": parent_uris,
            "size": size,
            "aspect_ratio": aspect_ratio,
            "camera_control": camera,
        }
        images.append(item)
        artifacts.append(
            _artifact(
                ArtifactType.COVER.value,
                uri,
                summary=f"自由画布生图 · {node_id} · 候选 {index + 1}",
                preview={**item, "uri": uri},
                variant_index=index,
            )
        )
    if not images:
        raise RuntimeError("gen_image empty result")
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "gen_image",
        "image": images[0],
        "images": images,
        "variants": images,
        "selected_variant_id": images[0]["id"],
        "artifacts": artifacts,
        "message": f"生图完成 · {model} · {size} · {len(images)} 张候选",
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
    video_provider: str | None = None,
    duration_sec: int | None = None,
    aspect_ratio: str | None = None,
    resolution: str | None = None,
    mode: str | None = None,
    style_lock: str | None = None,
    required_reference_count: int = 0,
    camera_control: dict[str, Any] | None = None,
    variant_count: int = 1,
) -> dict[str, Any]:
    settings = get_settings()
    effective_style_lock = optional_style_lock(style_lock, product_brief)
    provider = (video_provider or "").strip().lower() or None
    if provider == "minimax" and not video_model:
        model = settings.minimax_video_model
    elif provider == "apimart" and not video_model:
        model = settings.apimart_video_model
    elif provider == "tencent" and not video_model:
        model = settings.tencent_video_model
    else:
        model = video_model or resolve_video_model(product_brief=product_brief)
    text = (prompt or "").strip() or "电商竖屏短视频，商品主体清晰，缓慢推进，无字幕水印"
    text = apply_style_lock(text, effective_style_lock)
    camera = camera_control_from_node(camera_control)
    text = apply_camera_control(text, camera)
    from boombuble.media.model_catalog import (
        get_video_model_spec,
        validate_video_parameters,
    )

    model_spec = get_video_model_spec(model, provider)
    max_references = int((model_spec or {}).get("max_reference_images") or 1)
    unique_uris = list(dict.fromkeys(uri for uri in parent_uris if uri))
    if required_reference_count > max_references:
        raise RuntimeError(
            f"当前视频模型最多支持 {max_references} 张参考图，无法同时锁定 "
            f"{required_reference_count} 个角色，请切换支持多参考图的视频模型"
        )
    if len(unique_uris) > max_references:
        raise RuntimeError(
            f"当前视频模型最多支持 {max_references} 张参考图，但当前节点需要 "
            f"{len(unique_uris)} 张。请切换支持更多参考图的视频模型，或减少参考图"
        )
    selected_uris = unique_uris
    parents = await _load_parent_image_bytes(selected_uris)
    if not parents:
        raise RuntimeError("gen_video 需要上游生图节点输出作为参考图（请先连线生图节点并运行）")

    # Prefer public URLs for Seedance. Local uploads are converted to data URLs
    # so an extra reference can still participate when the local storage backend
    # is used; public object storage URLs remain the preferred path.
    image_urls: list[str] = []
    local_bytes: bytes | None = None
    for data, public in parents:
        if public and public.startswith("http"):
            image_urls.append(public)
        else:
            if local_bytes is None:
                local_bytes = data
            image_urls.append(_image_data_url(data))

    storage = get_storage()
    ratio = (aspect_ratio or settings.volc_video_ratio or "9:16").strip().replace("：", ":")
    dur = int(
        duration_sec
        or (model_spec or {}).get("default_duration")
        or settings.volc_video_duration_sec
    )
    selected_resolution = resolution or (
        str(
            (model_spec or {}).get("default_resolution")
            or (model_spec or {}).get("resolutions", [""])[0]
        )
        if (model_spec or {}).get("resolutions")
        else settings.volc_video_resolution
    )
    constraint = validate_video_parameters(
        model_id=model,
        provider=provider,
        duration=dur,
        resolution=selected_resolution,
        aspect_ratio=ratio,
    )
    if constraint:
        raise ValueError(f"video_model_constraint: {constraint['message']}")

    artifacts: list[dict[str, Any]] = []
    clips: list[dict[str, Any]] = []

    count = max(1, min(8, int(variant_count or 1)))
    if image_urls:
        client = get_video_client(provider)
        import uuid as _uuid

        for index in range(count):
            result = await client.generate_i2v(
                image_urls=image_urls,
                prompt=text,
                duration=dur,
                ratio=ratio,
                resolution=selected_resolution,
                generate_audio=True,
                model=model,
                mode=mode,
            )
            if not result.video_url:
                continue
            video_bytes = await download_bytes(result.video_url, timeout=180.0)
            run_token = _uuid.uuid4().hex[:12]
            rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.mp4"
            uri = await storage.put_bytes(rel, video_bytes, content_type="video/mp4")
            clip = {
                "id": f"{node_id}_variant_{index + 1}_{run_token}",
                "node_id": node_id,
                "kind": "gen_video",
                "prompt": text,
                "local_uri": uri,
                "remote_url": result.video_url,
                "image_urls": image_urls,
                "model": result.model or model,
                "duration_sec": dur,
                "aspect_ratio": ratio,
                "camera_control": camera,
                "method": f"{provider or 'volcengine'}_i2v",
            }
            clips.append(clip)
            artifacts.append(
                _artifact(
                    ArtifactType.VIDEO.value,
                    uri,
                    summary=f"自由画布视频 · {node_id} · 候选 {index + 1}",
                    preview=clip,
                    variant_index=index,
                )
            )
        if not clips:
            raise RuntimeError("video task no url")
        return {
            "ok": True,
            "node_id": node_id,
            "kind": "gen_video",
            "clips": clips,
            "variants": clips,
            "selected_variant_id": clips[0]["id"],
            "primary_video_uri": clips[0]["local_uri"],
            "artifacts": artifacts,
            "message": f"视频完成 · {model} · {ratio} · {dur}s",
        }

    # Fallback: Ken Burns from local still (no public URL for Seedance)
    if not local_bytes:
        raise RuntimeError("no parent image bytes for video")
    import tempfile
    import uuid as _uuid

    for index in range(count):
        tmp_dir = Path(tempfile.mkdtemp(prefix="bb_free_"))
        img_path = tmp_dir / "src.jpg"
        img_path.write_bytes(local_bytes)
        out_path = tmp_dir / "out.mp4"
        await ken_burns_from_image(img_path, out_path, duration_sec=float(dur))
        run_token = _uuid.uuid4().hex[:12]
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.mp4"
        uri = await storage.put_bytes(rel, out_path.read_bytes(), content_type="video/mp4")
        clip = {
            "id": f"{node_id}_variant_{index + 1}_{run_token}",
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
                summary=f"自由画布视频(Ken Burns) · {node_id} · 候选 {index + 1}",
                preview=clip,
                variant_index=index,
            )
        )
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "gen_video",
        "clips": clips,
        "variants": clips,
        "selected_variant_id": clips[0]["id"],
        "primary_video_uri": clips[0]["local_uri"],
        "artifacts": artifacts,
        "message": "视频完成 · Ken Burns（上游无公网图 URL）",
    }


async def run_text(
    *,
    job_id: str,
    version: int,
    node_id: str,
    prompt: str,
) -> dict[str, Any]:
    """Commit a text free-node (no media generation).

    Text nodes hold scripts / prompts for downstream TTS or generation.
    Running them validates non-empty content and marks the node ready.
    """
    _ = job_id, version  # kept for signature parity with other runners
    text = (prompt or "").strip()
    if not text:
        raise RuntimeError("文本节点内容为空，请先填写文案")
    preview = text if len(text) <= 120 else text[:117] + "…"
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "text",
        "text": text,
        "message": f"文本已就绪（{len(text)} 字）",
        "preview": preview,
        "artifacts": [],
    }


async def run_gen_tts(
    *,
    job_id: str,
    version: int,
    node_id: str,
    prompt: str,
    provider: str | None = None,
    voice: str | None = None,
) -> dict[str, Any]:
    """Synthesize speech for a TTS free node → audio artifact."""
    import uuid as _uuid

    from boombuble.tts.factory import get_tts_provider

    text = (prompt or "").strip()
    if not text:
        raise RuntimeError("TTS 文案为空，请先填写配音文案")
    provider_obj = get_tts_provider(provider)
    result = await provider_obj.synthesize(text, voice_id=voice or None)
    storage = get_storage()
    run_token = _uuid.uuid4().hex[:12]
    rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.{result.extension}"
    uri = await storage.put_bytes(rel, result.audio_bytes, content_type=result.content_type)
    audio = {
        "node_id": node_id,
        "kind": "tts",
        "text": text,
        "local_uri": uri,
        "provider": result.provider,
        "voice": result.voice_id,
        "duration_sec": result.duration_sec,
        "content_type": result.content_type,
        "extension": result.extension,
    }
    artifacts = [
        _artifact(
            ArtifactType.AUDIO.value,
            uri,
            summary=f"自由画布配音 · {node_id}",
            preview={
                "node_id": node_id,
                "kind": "tts",
                "provider": result.provider,
                "voice": result.voice_id,
                "text": text[:120],
            },
        )
    ]
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "tts",
        "audio": audio,
        "artifacts": artifacts,
        "message": f"配音完成 · {result.provider} · {result.voice_id}",
    }


async def _media_bytes(uri: str) -> bytes:
    if uri.startswith(("http://", "https://")):
        return await download_bytes(uri, timeout=180.0, retries=2)
    storage = get_storage()
    path = storage.resolve_local_path(uri)
    if path and path.is_file():
        return path.read_bytes()
    return await storage.get_bytes(uri)


async def _materialize_media(uri: str, directory: Path, name: str, default_suffix: str) -> Path:
    from boombuble.media.canvas_processing import suffix_for_uri

    path = directory / f"{name}{suffix_for_uri(uri, default_suffix)}"
    path.write_bytes(await _media_bytes(uri))
    return path


async def _persist_runninghub_processing(
    *,
    job_id: str,
    version: int,
    node_id: str,
    kind: str,
    prompt: str,
    task_id: str,
    remote_url: str,
) -> dict[str, Any]:
    import uuid as _uuid

    from boombuble.media.canvas_processing import suffix_for_uri

    suffix = suffix_for_uri(remote_url, ".png")
    content_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(suffix, "image/png")
    result_bytes = await download_bytes(remote_url, timeout=180.0, retries=2)
    run_token = _uuid.uuid4().hex[:12]
    storage = get_storage()
    uri = await storage.put_bytes(
        f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}{suffix}",
        result_bytes,
        content_type=content_type,
    )
    method = {
        "remove_background": "RunningHub AI 抠图",
        "outpaint": "RunningHub 生成式扩图",
        "upscale": "RunningHub AI 超分",
        "inpaint": "RunningHub 生成式局部重绘",
    }[kind]
    item = {
        "id": f"{node_id}_variant_1_{run_token}",
        "node_id": node_id,
        "kind": kind,
        "prompt": prompt,
        "local_uri": uri,
        "remote_url": remote_url,
        "method": method,
        "provider": "runninghub",
        "provider_task_id": task_id,
    }
    return {
        "ok": True,
        "kind": kind,
        "node_id": node_id,
        "image": item,
        "variants": [item],
        "selected_variant_id": item["id"],
        "provider_task_id": task_id,
        "artifacts": [
            _artifact(
                ArtifactType.COVER.value,
                uri,
                summary=f"素材处理 · {method} · {node_id}",
                preview=item,
            )
        ],
        "message": f"处理完成 · {method}",
    }


async def run_canvas_media_operation(
    *,
    job_id: str,
    version: int,
    node_id: str,
    kind: str,
    prompt: str,
    parent_uris: list[str],
    input_media: list[dict[str, Any]],
    operation_config: dict[str, Any],
    duration_sec: int | None = None,
    provider: str | None = None,
    provider_config_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one professional-editing node and persist its output."""

    import json
    import tempfile
    import uuid as _uuid

    from boombuble.media.canvas_processing import (
        expand_image,
        remove_background,
        repair_masked_area,
        subtitle_text_to_srt,
        timeline_document,
        upscale_image,
    )
    from boombuble.media.compose import compose_timeline

    storage = get_storage()
    run_token = _uuid.uuid4().hex[:12]
    inputs = [item for item in input_media if item.get("uri")]
    if not inputs:
        inputs = [{"uri": uri, "port": "input"} for uri in parent_uris if uri]

    if kind == "subtitle":
        text = (prompt or "").strip()
        srt = subtitle_text_to_srt(text, duration_sec=duration_sec)
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.srt"
        uri = await storage.put_bytes(rel, srt.encode("utf-8"), content_type="application/x-subrip")
        return {
            "ok": True,
            "kind": kind,
            "node_id": node_id,
            "subtitle": {"local_uri": uri, "line_count": srt.count(" --> ")},
            "artifacts": [
                _artifact(
                    ArtifactType.SUBTITLE.value,
                    uri,
                    summary=f"字幕文件 · {node_id}",
                    preview={"text": text[:240], "line_count": srt.count(" --> ")},
                )
            ],
            "message": f"字幕已生成 · {srt.count(' --> ')} 条",
        }

    if kind == "bgm":
        source = next((item for item in inputs if item.get("port") in {"audio", "bgm"}), None)
        source = source or (inputs[0] if inputs else None)
        if not source:
            raise RuntimeError("BGM 节点需要连接一个音频输出")
        data = await _media_bytes(str(source["uri"]))
        from boombuble.media.canvas_processing import suffix_for_uri

        suffix = suffix_for_uri(str(source["uri"]), ".mp3")
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}{suffix}"
        uri = await storage.put_bytes(rel, data, content_type="audio/mpeg")
        return {
            "ok": True,
            "kind": kind,
            "node_id": node_id,
            "audio": {"local_uri": uri, "volume": float(operation_config.get("bgm_volume", 0.2))},
            "artifacts": [
                _artifact(ArtifactType.AUDIO.value, uri, summary=f"背景音乐 · {node_id}")
            ],
            "message": "BGM 已就绪",
        }

    if kind in {"remove_background", "outpaint", "upscale", "inpaint"}:
        source = next((item for item in inputs if item.get("port") == "image"), None)
        source = source or (inputs[0] if inputs else None)
        if not source:
            raise RuntimeError("素材处理节点需要连接一张上游图片")
        source_bytes = await _media_bytes(str(source["uri"]))
        selected_provider = str(
            provider or get_default_provider("processing", "local") or "local"
        ).lower()
        mask = next((item for item in inputs if item.get("port") == "mask"), None)
        if mask is None and kind == "inpaint" and len(inputs) > 1:
            mask = inputs[1]
        if selected_provider == "runninghub":
            from boombuble.media.runninghub import (
                RunningHubClient,
                has_processing_workflow,
            )

            provider_config = effective_config("runninghub", "processing")
            snapshot = dict(provider_config_snapshot or {})
            workflows = dict(snapshot.get("config") or provider_config.get("config") or {})
            if not has_processing_workflow(workflows, kind):
                label = {
                    "remove_background": "抠图",
                    "outpaint": "扩图",
                    "upscale": "超分",
                    "inpaint": "局部重绘",
                }.get(kind, kind)
                raise RuntimeError(f"RunningHub 未配置{label}工作流，请切换到本地处理")
            ensure_enabled("runninghub", "processing")
        if selected_provider == "runninghub":
            api_key = str(provider_config.get("api_key") or "")
            if not api_key:
                raise RuntimeError("RunningHub API Key 未配置")
            client = RunningHubClient(
                api_key=api_key,
                base_url=str(
                    snapshot.get("base_url")
                    or provider_config.get("base_url")
                    or "https://www.runninghub.cn"
                ),
                timeout_sec=float(workflows.get("timeout_sec") or 600),
                poll_interval_sec=float(workflows.get("poll_interval_sec") or 3),
            )
            result = await client.run_processing_workflow(
                kind=kind,
                config=workflows,
                source_bytes=source_bytes,
                mask_bytes=(await _media_bytes(str(mask["uri"])) if mask is not None else None),
                prompt=prompt,
                operation_config=operation_config,
                access_password=str(provider_config.get("secret_key") or "") or None,
            )
            return await _persist_runninghub_processing(
                job_id=job_id,
                version=version,
                node_id=node_id,
                kind=kind,
                prompt=prompt,
                task_id=result.task_id,
                remote_url=result.urls[0],
            )
        if selected_provider != "local":
            raise RuntimeError(f"不支持的素材处理渠道：{selected_provider}")
        if kind == "remove_background":
            result_bytes = remove_background(
                source_bytes,
                threshold=int(operation_config.get("background_threshold", 36)),
            )
            method = "边缘背景估计抠图"
        elif kind == "outpaint":
            result_bytes = expand_image(
                source_bytes,
                pixels=int(operation_config.get("expand_pixels", 256)),
                mode=str(operation_config.get("fill_mode", "blur")),
            )
            method = "本地模糊扩边"
        elif kind == "upscale":
            result_bytes = upscale_image(
                source_bytes, factor=int(operation_config.get("scale_factor", 2))
            )
            method = "Lanczos 高清放大"
        else:
            if mask is None:
                raise RuntimeError("局部修复节点需要连接原图和遮罩图")
            result_bytes = repair_masked_area(
                source_bytes,
                await _media_bytes(str(mask["uri"])),
                radius=int(operation_config.get("repair_radius", 24)),
            )
            method = "遮罩邻域修复"
        rel = f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.png"
        uri = await storage.put_bytes(rel, result_bytes, content_type="image/png")
        item = {
            "id": f"{node_id}_variant_1_{run_token}",
            "node_id": node_id,
            "kind": kind,
            "local_uri": uri,
            "method": method,
        }
        return {
            "ok": True,
            "kind": kind,
            "node_id": node_id,
            "image": item,
            "variants": [item],
            "selected_variant_id": item["id"],
            "artifacts": [
                _artifact(
                    ArtifactType.COVER.value,
                    uri,
                    summary=f"素材处理 · {method} · {node_id}",
                    preview=item,
                )
            ],
            "message": f"处理完成 · {method}",
        }

    if kind != "timeline":
        raise RuntimeError(f"不支持的素材处理节点：{kind}")

    clips = [item for item in inputs if item.get("port") == "video"]
    if not clips:
        clips = [
            item for item in inputs if str(item.get("kind") or "") in {"gen_video", "timeline"}
        ]
    if not clips:
        raise RuntimeError("时间线至少需要连接一个视频节点")
    render_clips = _timeline_render_clips(clips, operation_config)
    voice = next((item for item in inputs if item.get("port") == "voice"), None)
    bgm = next((item for item in inputs if item.get("port") == "bgm"), None)
    subtitle = next((item for item in inputs if item.get("port") == "subtitle"), None)
    with tempfile.TemporaryDirectory(prefix="bb_canvas_timeline_") as tmp:
        directory = Path(tmp)
        materialized: dict[str, Path] = {}
        for index, item in enumerate(render_clips):
            uri = str(item["uri"])
            if uri not in materialized:
                materialized[uri] = await _materialize_media(
                    uri,
                    directory,
                    f"clip_source_{index}",
                    ".mp4",
                )
        clip_paths = [materialized[str(item["uri"])] for item in render_clips]
        voice_path = (
            await _materialize_media(str(voice["uri"]), directory, "voice", ".mp3")
            if voice
            else None
        )
        bgm_path = (
            await _materialize_media(str(bgm["uri"]), directory, "bgm", ".mp3") if bgm else None
        )
        subtitle_path = (
            await _materialize_media(str(subtitle["uri"]), directory, "subtitle", ".srt")
            if subtitle and bool(operation_config.get("burn_subtitles", True))
            else None
        )
        output_path = directory / "final.mp4"
        settings = get_settings()
        render_engine = str(operation_config.get("render_engine") or "ffmpeg")
        has_precise_segments = isinstance(operation_config.get("timeline_segments"), list)
        if has_precise_segments and (
            render_engine != "hyperframes" or not settings.hyperframes_enabled
        ):
            raise RuntimeError("专业剪辑需要启用 HyperFrames 渲染服务，剪辑工程已保留")
        use_hyperframes = render_engine == "hyperframes" and settings.hyperframes_enabled
        if use_hyperframes:
            from boombuble.media.hyperframes import (
                HyperFramesRenderError,
                render_timeline_with_hyperframes,
            )

            try:
                result = await render_timeline_with_hyperframes(
                    clip_paths,
                    output_path,
                    clip_sources=render_clips,
                    voice_path=voice_path,
                    bgm_path=bgm_path,
                    subtitle_path=subtitle_path,
                    bgm_volume=float(operation_config.get("bgm_volume", 0.2)),
                    options=operation_config,
                    settings=settings,
                )
            except HyperFramesRenderError as exc:
                if has_precise_segments:
                    raise HyperFramesRenderError(
                        "专业剪辑渲染失败；为避免丢失拆分和裁剪，没有回退普通拼接"
                    ) from exc
                if not settings.hyperframes_fallback_to_ffmpeg:
                    raise
                log.warning("hyperframes_render_fallback", error=str(exc))
                result = await compose_timeline(
                    clip_paths,
                    output_path,
                    voice_path=voice_path,
                    bgm_path=bgm_path,
                    subtitle_path=subtitle_path,
                    bgm_volume=float(operation_config.get("bgm_volume", 0.2)),
                    target_duration_sec=operation_config.get("target_duration_sec"),
                )
                result.meta["fallback_from"] = "hyperframes"
        else:
            result = await compose_timeline(
                clip_paths,
                output_path,
                voice_path=voice_path,
                bgm_path=bgm_path,
                subtitle_path=subtitle_path,
                bgm_volume=float(operation_config.get("bgm_volume", 0.2)),
                target_duration_sec=operation_config.get("target_duration_sec"),
            )
        video_uri = await storage.put_file(
            f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.mp4",
            output_path,
            content_type="video/mp4",
        )
    timeline = timeline_document(
        clips=[str(item["uri"]) for item in render_clips],
        clip_sources=render_clips,
        voice=str(voice["uri"]) if voice else None,
        bgm=str(bgm["uri"]) if bgm else None,
        subtitle=str(subtitle["uri"]) if subtitle else None,
        options=operation_config,
        actual_engine=result.method,
    )
    timeline_uri = await storage.put_bytes(
        f"jobs/{job_id}/v{version}/free/{node_id}_{run_token}.timeline.json",
        json.dumps(timeline, ensure_ascii=False, indent=2).encode("utf-8"),
        content_type="application/json",
    )
    clip = {
        "id": f"{node_id}_variant_1_{run_token}",
        "node_id": node_id,
        "kind": kind,
        "local_uri": video_uri,
        "duration_sec": result.duration_sec,
        "method": result.method,
        "timeline_uri": timeline_uri,
    }
    engine_label = "HyperFrames" if result.method == "hyperframes" else "FFmpeg"
    return {
        "ok": True,
        "kind": kind,
        "node_id": node_id,
        "clips": [clip],
        "variants": [clip],
        "selected_variant_id": clip["id"],
        "primary_video_uri": video_uri,
        "artifacts": [
            _artifact(
                ArtifactType.VIDEO.value, video_uri, summary=f"时间线成片 · {node_id}", preview=clip
            ),
            _artifact(
                ArtifactType.TIMELINE.value,
                timeline_uri,
                summary=f"时间线工程 · {node_id}",
                preview=timeline,
            ),
        ],
        "message": f"成片完成 · {len(render_clips)} 个剪辑片段 · {engine_label}",
    }


async def query_generation(
    *, request: dict[str, Any], provider_task_id: str
) -> dict[str, Any] | None:
    """Reconcile an ambiguously timed-out video task without resubmitting it.

    Only adapters exposing a non-blocking ``get_task`` method participate.
    Unsupported providers return ``None`` and remain manually retryable.
    """

    kind = str(request.get("kind") or "")
    if not provider_task_id:
        return None
    if kind in {"remove_background", "outpaint", "upscale", "inpaint"}:
        snapshot = request.get("provider_config_snapshot") or {}
        provider = str(
            request.get("provider")
            or (snapshot.get("name") if isinstance(snapshot, dict) else "")
            or get_default_provider("processing", "local")
        ).lower()
        if provider != "runninghub":
            return None
        from boombuble.media.runninghub import RunningHubClient

        config = effective_config("runninghub", "processing")
        client = RunningHubClient(
            api_key=str(config.get("api_key") or ""),
            base_url=str(
                (snapshot.get("base_url") if isinstance(snapshot, dict) else "")
                or config.get("base_url")
                or "https://www.runninghub.cn"
            ),
            timeout_sec=30,
        )
        result = await client.query_task(provider_task_id)
        if result.status not in {"SUCCESS", "SUCCEEDED", "COMPLETED", "DONE"} or not result.urls:
            return None
        return await _persist_runninghub_processing(
            job_id=str(request.get("job_id") or ""),
            version=int(request.get("version") or 1),
            node_id=str(request.get("node_id") or ""),
            kind=kind,
            prompt=str(request.get("prompt") or ""),
            task_id=provider_task_id,
            remote_url=result.urls[0],
        )
    if kind != "gen_video":
        return None
    provider = str(request.get("provider") or "").strip().lower() or None
    client = get_video_client(provider)
    query = getattr(client, "get_task", None)
    if not callable(query):
        return None
    result = await query(provider_task_id)
    status = str(getattr(result, "status", "") or "").lower()
    if status not in {"success", "succeeded", "done", "completed"}:
        return None
    remote_url = str(getattr(result, "video_url", "") or "")
    if not remote_url:
        return None
    video_bytes = await download_bytes(remote_url, timeout=180.0)
    storage = get_storage()
    import uuid as _uuid

    node_id = str(request.get("node_id") or "")
    run_token = _uuid.uuid4().hex[:12]
    rel = (
        f"jobs/{request.get('job_id')}/v{int(request.get('version') or 1)}/"
        f"free/{node_id}_{run_token}.mp4"
    )
    uri = await storage.put_bytes(rel, video_bytes, content_type="video/mp4")
    clip = {
        "id": f"{node_id}_variant_1_{run_token}",
        "node_id": node_id,
        "kind": "gen_video",
        "prompt": str(request.get("prompt") or ""),
        "local_uri": uri,
        "remote_url": remote_url,
        "model": str(getattr(result, "model", "") or request.get("model") or ""),
        "method": f"{provider or 'volcengine'}_reconciled",
        "provider_task_id": provider_task_id,
    }
    return {
        "ok": True,
        "node_id": node_id,
        "kind": "gen_video",
        "clips": [clip],
        "variants": [clip],
        "selected_variant_id": clip["id"],
        "primary_video_uri": uri,
        "provider_task_id": provider_task_id,
        "artifacts": [
            _artifact(
                ArtifactType.VIDEO.value,
                uri,
                summary=f"自由画布视频（状态对账） · {node_id}",
                preview=clip,
                variant_index=0,
            )
        ],
        "message": "已通过渠道任务查询恢复结果，未重复提交生成请求",
    }


async def cancel_generation(
    *,
    kind: str,
    provider: str | None,
    provider_task_id: str,
    provider_config_snapshot: dict[str, Any] | None = None,
) -> bool:
    """Physically cancel supported provider tasks when a task id is available."""

    if kind not in {"remove_background", "outpaint", "upscale", "inpaint"}:
        return False
    selected = str(provider or get_default_provider("processing", "local")).lower()
    if selected != "runninghub" or not provider_task_id:
        return False
    from boombuble.media.runninghub import RunningHubClient

    config = effective_config("runninghub", "processing")
    snapshot = dict(provider_config_snapshot or {})
    client = RunningHubClient(
        api_key=str(config.get("api_key") or ""),
        base_url=str(
            snapshot.get("base_url") or config.get("base_url") or "https://www.runninghub.cn"
        ),
        timeout_sec=30,
    )
    return await client.cancel_task(provider_task_id)
