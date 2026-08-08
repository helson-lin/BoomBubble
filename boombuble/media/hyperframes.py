"""Client for the isolated HyperFrames render service.

The browser renderer intentionally lives outside the API and Python worker
processes. This adapter transfers already-authorized local timeline inputs to
that service and returns one deterministic MP4 to the normal artifact pipeline.
"""

from __future__ import annotations

import json
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import httpx

from boombuble.config import Settings, get_settings
from boombuble.media.compose import ComposeResult, probe_duration_sec


class HyperFramesRenderError(RuntimeError):
    """A safe, user-displayable HyperFrames integration failure."""


def _number(value: Any, fallback: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(minimum, min(maximum, parsed))


def _resolution(aspect_ratio: str, options: dict[str, Any]) -> tuple[int, int]:
    width = int(_number(options.get("render_width"), 1080, 320, 7680))
    height = int(_number(options.get("render_height"), 1920, 320, 7680))
    if aspect_ratio == "16:9" and height > width:
        return height, width
    if aspect_ratio == "1:1":
        side = min(width, height)
        return side, side
    return width, height


async def _clip_manifest(
    clip_paths: list[Path],
    clip_sources: list[dict[str, Any]],
    options: dict[str, Any],
) -> list[dict[str, Any]]:
    edits = options.get("clip_edits") if isinstance(options.get("clip_edits"), dict) else {}
    clips: list[dict[str, Any]] = []
    for index, path in enumerate(clip_paths):
        duration = await probe_duration_sec(path) or 1.0
        source = clip_sources[index] if index < len(clip_sources) else {}
        node_id = str(source.get("node_id") or f"clip_{index}")
        segment = source.get("timeline_segment")
        edit = (
            segment
            if isinstance(segment, dict)
            else edits.get(node_id)
            if isinstance(edits.get(node_id), dict)
            else {}
        )
        trim_start = _number(edit.get("trim_start_sec"), 0, 0, max(0, duration - 0.05))
        trim_end = _number(edit.get("trim_end_sec"), duration, trim_start + 0.05, duration)
        clips.append(
            {
                "field": f"clip_{index}",
                "node_id": node_id,
                "segment_id": str(source.get("segment_id") or f"segment:{node_id}:{index}"),
                "label": str(source.get("title") or node_id),
                "duration_sec": duration,
                "trim_start_sec": trim_start,
                "trim_end_sec": trim_end,
                "volume": _number(edit.get("volume"), 1, 0, 1),
                "transition": "none" if edit.get("transition") == "none" else "crossfade",
            }
        )
    return clips


async def render_timeline_with_hyperframes(
    clip_paths: list[Path],
    output_path: Path,
    *,
    clip_sources: list[dict[str, Any]],
    voice_path: Path | None = None,
    bgm_path: Path | None = None,
    subtitle_path: Path | None = None,
    bgm_volume: float = 0.2,
    options: dict[str, Any] | None = None,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> ComposeResult:
    """Render a timeline through authenticated multipart service transport."""

    cfg = settings or get_settings()
    if not cfg.hyperframes_enabled:
        raise HyperFramesRenderError("HyperFrames 渲染服务尚未启用")
    if len(cfg.hyperframes_render_token) < 24:
        raise HyperFramesRenderError("HyperFrames 服务令牌未正确配置")
    if not clip_paths:
        raise HyperFramesRenderError("HyperFrames 时间线至少需要一个视频片段")

    render_options = dict(options or {})
    render_options.setdefault("render_width", cfg.render_width)
    render_options.setdefault("render_height", cfg.render_height)
    width, height = _resolution(str(render_options.get("aspect_ratio") or "9:16"), render_options)
    clips = await _clip_manifest(clip_paths, clip_sources, render_options)
    manifest = {
        "version": 1,
        "width": width,
        "height": height,
        "fps": int(_number(render_options.get("fps"), 30, 24, 60)),
        "quality": str(render_options.get("quality") or "standard"),
        "transition_seconds": _number(render_options.get("transition_seconds"), 0.35, 0, 1.5),
        "bgm_volume": _number(bgm_volume, 0.2, 0, 1),
        "clips": clips,
    }

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        files: list[tuple[str, tuple[str, Any, str]]] = []
        for index, path in enumerate(clip_paths):
            handle = stack.enter_context(Path(path).open("rb"))
            files.append((f"clip_{index}", (Path(path).name, handle, "video/mp4")))
        for field, path, content_type in (
            ("voice", voice_path, "audio/mpeg"),
            ("bgm", bgm_path, "audio/mpeg"),
            ("subtitle", subtitle_path, "application/x-subrip"),
        ):
            if path:
                handle = stack.enter_context(Path(path).open("rb"))
                files.append((field, (Path(path).name, handle, content_type)))

        owns_client = client is None
        http = client or httpx.AsyncClient(
            timeout=httpx.Timeout(cfg.hyperframes_timeout_sec, connect=10.0)
        )
        try:
            response = await http.post(
                f"{cfg.hyperframes_renderer_url.rstrip('/')}/v1/render",
                headers={"Authorization": f"Bearer {cfg.hyperframes_render_token}"},
                data={"manifest": json.dumps(manifest, ensure_ascii=False)},
                files=files,
            )
        except httpx.HTTPError as exc:
            raise HyperFramesRenderError("HyperFrames 渲染服务暂时不可用") from exc
        finally:
            if owns_client:
                await http.aclose()

    if response.status_code != 200:
        message = "HyperFrames 渲染失败"
        try:
            payload = response.json()
            if isinstance(payload, dict) and payload.get("error"):
                message = f"{message}：{str(payload['error'])[:240]}"
        except (ValueError, TypeError):
            pass
        raise HyperFramesRenderError(message)
    content_type = response.headers.get("content-type", "")
    if "video/mp4" not in content_type or len(response.content) < 512:
        raise HyperFramesRenderError("HyperFrames 返回了无效的成片文件")

    output_path.write_bytes(response.content)
    duration = await probe_duration_sec(output_path)
    layers = ["clips"]
    if voice_path:
        layers.append("voice")
    if bgm_path:
        layers.append("bgm")
    if subtitle_path:
        layers.append("subtitles")
    return ComposeResult(
        output_path=output_path,
        duration_sec=duration,
        clip_count=len(clip_paths),
        has_voice=bool(voice_path),
        method="hyperframes",
        meta={
            "engine": "hyperframes",
            "request_id": response.headers.get("x-hyperframes-request-id"),
            "layers": layers,
            "bgm_volume": bgm_volume,
            "fps": manifest["fps"],
            "quality": manifest["quality"],
        },
    )
