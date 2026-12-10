"""Extract representative still frames from a stored video."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from boombuble.media.compose import _run, find_ffmpeg, probe_duration_sec


@dataclass(frozen=True)
class ExtractedKeyframe:
    path: Path
    index: int
    timestamp_sec: float


def representative_timestamps(duration_sec: float, max_frames: int = 6) -> list[float]:
    """Choose stable, evenly distributed preview points without seeking past EOF."""

    if not math.isfinite(duration_sec) or duration_sec <= 0:
        return []
    limit = min(12, max(1, int(max_frames)))
    count = min(limit, max(1, math.ceil(duration_sec / 2)))
    if duration_sec >= 2 and count < 2:
        count = 2
    margin = min(0.1, duration_sec * 0.02)
    if count == 1:
        return [round(duration_sec / 2, 3)]
    span = max(0.0, duration_sec - margin * 2)
    return [round(margin + span * index / (count - 1), 3) for index in range(count)]


async def extract_representative_keyframes(
    video_path: Path,
    output_dir: Path,
    *,
    max_frames: int = 6,
) -> list[ExtractedKeyframe]:
    """Decode representative JPEG frames with FFmpeg."""

    duration = await probe_duration_sec(video_path)
    if duration is None:
        raise RuntimeError("无法读取视频时长")
    timestamps = representative_timestamps(duration, max_frames)
    if not timestamps:
        raise RuntimeError("视频中没有可提取的画面")

    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg()
    frames: list[ExtractedKeyframe] = []
    for index, timestamp in enumerate(timestamps, start=1):
        output_path = output_dir / f"frame_{index:02d}.jpg"
        code, _out, _err = await _run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-ss",
                f"{timestamp:.3f}",
                "-i",
                str(video_path),
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(output_path),
            ],
            label=f"extract-keyframe-{index}",
        )
        if code == 0 and output_path.is_file() and output_path.stat().st_size > 0:
            frames.append(
                ExtractedKeyframe(
                    path=output_path,
                    index=index,
                    timestamp_sec=timestamp,
                )
            )
    if not frames:
        raise RuntimeError("关键帧提取失败")
    return frames
