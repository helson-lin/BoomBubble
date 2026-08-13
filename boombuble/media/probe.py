"""Truthful media probing used by professional QA nodes."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from boombuble.media.compose import find_ffmpeg, find_ffprobe

_SIZE_RE = re.compile(r"(?<!\d)(\d{2,5})x(\d{2,5})(?!\d)")
_VIDEO_CODEC_RE = re.compile(r"Video:\s*([^,\s]+)", re.IGNORECASE)
_AUDIO_CODEC_RE = re.compile(r"Audio:\s*([^,\s]+)", re.IGNORECASE)
_OUT_TIME_US_RE = re.compile(r"^out_time_us=(\d+)$", re.MULTILINE)
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


async def _run(command: list[str], *, timeout_seconds: float = 120.0) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=timeout_seconds,
        )
    except TimeoutError:
        process.kill()
        stdout, stderr = await process.communicate()
        return (
            124,
            (stdout or b"").decode("utf-8", errors="replace"),
            ((stderr or b"").decode("utf-8", errors="replace") + "\nprobe timed out"),
        )
    return (
        int(process.returncode or 0),
        (stdout or b"").decode("utf-8", errors="replace"),
        (stderr or b"").decode("utf-8", errors="replace"),
    )


def _positive_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _positive_int(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _decoded_duration_sec(progress: str) -> float | None:
    values = [int(item) for item in _OUT_TIME_US_RE.findall(progress)]
    return max(values) / 1_000_000 if values else None


def _covers_declared_duration(decoded: float | None, declared: float | None) -> bool:
    if decoded is None or declared is None:
        return False
    tolerance = max(0.12, declared * 0.05)
    return decoded + tolerance >= declared


def _duration_from_ffmpeg(stderr: str) -> float | None:
    match = _DURATION_RE.search(stderr)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


async def probe_media_info(path: Path | str) -> dict[str, Any]:
    """Measure decodability, dimensions, duration, codecs and audio streams.

    Missing evidence remains ``None``. This function never substitutes a
    default resolution, because a QA report must distinguish an unreadable
    file from a valid portrait video.
    """

    source = Path(path)
    if not source.is_file() or source.stat().st_size <= 0:
        return {
            "decodable": False,
            "duration_sec": None,
            "width": None,
            "height": None,
            "aspect_ratio": None,
            "video_codec": None,
            "audio_codec": None,
            "audio_stream_count": 0,
        }

    metadata: dict[str, Any] | None = None
    ffprobe = find_ffprobe()
    if ffprobe:
        code, stdout, _stderr = await _run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(source),
            ]
        )
        if code == 0:
            try:
                payload = json.loads(stdout or "{}")
            except json.JSONDecodeError:
                payload = {}
            streams = [item for item in payload.get("streams") or [] if isinstance(item, dict)]
            video = next(
                (item for item in streams if str(item.get("codec_type")) == "video"),
                None,
            )
            audio = [item for item in streams if str(item.get("codec_type")) == "audio"]
            width = _positive_int((video or {}).get("width"))
            height = _positive_int((video or {}).get("height"))
            duration = _positive_float((payload.get("format") or {}).get("duration"))
            if duration is None:
                duration = _positive_float((video or {}).get("duration"))
            metadata = {
                "decodable": False,
                "duration_sec": duration,
                "width": width,
                "height": height,
                "aspect_ratio": (width / height if width and height else None),
                "video_codec": str((video or {}).get("codec_name") or "") or None,
                "audio_codec": str((audio[0] if audio else {}).get("codec_name") or "") or None,
                "audio_stream_count": len(audio),
            }

    ffmpeg = find_ffmpeg()
    if metadata is not None:
        decode_code, decode_stdout, _stderr = await _run(
            [
                ffmpeg,
                "-v",
                "error",
                "-xerror",
                "-nostdin",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-f",
                "null",
                "-progress",
                "pipe:1",
                "-nostats",
                "-",
            ]
        )
        metadata["decodable"] = bool(
            decode_code == 0
            and metadata.get("width")
            and metadata.get("height")
            and metadata.get("duration_sec")
            and _covers_declared_duration(
                _decoded_duration_sec(decode_stdout),
                metadata.get("duration_sec"),
            )
        )
        return metadata

    _code, _stdout, stderr = await _run([ffmpeg, "-i", str(source)])
    video_line = next((line for line in stderr.splitlines() if "Video:" in line), "")
    audio_lines = [line for line in stderr.splitlines() if "Audio:" in line]
    size = _SIZE_RE.search(video_line)
    width = int(size.group(1)) if size else None
    height = int(size.group(2)) if size else None
    duration = _duration_from_ffmpeg(stderr)
    video_codec = _VIDEO_CODEC_RE.search(video_line)
    audio_codec = _AUDIO_CODEC_RE.search(audio_lines[0]) if audio_lines else None
    decode_code, decode_stdout, _decode_stderr = await _run(
        [
            ffmpeg,
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-progress",
            "pipe:1",
            "-nostats",
            "-",
        ]
    )
    return {
        "decodable": bool(
            decode_code == 0
            and video_line
            and width
            and height
            and duration
            and _covers_declared_duration(_decoded_duration_sec(decode_stdout), duration)
        ),
        "duration_sec": duration,
        "width": width,
        "height": height,
        "aspect_ratio": (width / height if width and height else None),
        "video_codec": video_codec.group(1) if video_codec else None,
        "audio_codec": audio_codec.group(1) if audio_codec else None,
        "audio_stream_count": len(audio_lines),
    }
