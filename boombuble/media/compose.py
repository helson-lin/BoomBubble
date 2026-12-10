"""FFmpeg helpers: concat Seedance clips and mix TTS narration.

Uses system `ffmpeg` when available, otherwise the static binary from
`imageio-ffmpeg` (no brew install required on macOS).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from boombuble.logging_setup import get_logger

log = get_logger(__name__)

_DURATION_RE = re.compile(
    r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def find_ffmpeg() -> str:
    """Resolve ffmpeg executable path."""
    which = shutil.which("ffmpeg")
    if which:
        return which
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "ffmpeg not found. Install system ffmpeg or `pip install imageio-ffmpeg`."
        ) from exc


def find_ffprobe() -> str | None:
    which = shutil.which("ffprobe")
    if which:
        return which
    # imageio-ffmpeg ships ffmpeg only; probe via ffmpeg -i
    return None


async def _run(
    cmd: list[str],
    *,
    label: str = "ffmpeg",
    expect_ok: bool = True,
) -> tuple[int, str, str]:
    log.info("ffmpeg_run", label=label, cmd=" ".join(cmd[:12]))
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, stderr_b = await proc.communicate()
    out = (stdout_b or b"").decode("utf-8", errors="replace")
    err = (stderr_b or b"").decode("utf-8", errors="replace")
    if expect_ok and proc.returncode != 0:
        log.warning(
            "ffmpeg_failed",
            label=label,
            code=proc.returncode,
            stderr=err[-800:],
        )
    return proc.returncode or 0, out, err


async def probe_duration_sec(path: Path | str) -> float | None:
    """Return media duration in seconds, or None if unknown."""
    p = Path(path)
    if not p.is_file():
        return None

    ffprobe = find_ffprobe()
    if ffprobe:
        code, out, err = await _run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(p),
            ],
            label="ffprobe",
        )
        if code == 0:
            try:
                data = json.loads(out or "{}")
                dur = float((data.get("format") or {}).get("duration"))
                if dur > 0:
                    return dur
            except (TypeError, ValueError, json.JSONDecodeError):
                pass

    # Fallback: parse `ffmpeg -i` stderr (works with imageio-ffmpeg binary).
    # Exit code is non-zero when no output is specified — expected.
    ffmpeg = find_ffmpeg()
    _code, _out, err = await _run([ffmpeg, "-i", str(p)], label="ffmpeg-i", expect_ok=False)
    m = _DURATION_RE.search(err or "")
    if not m:
        return None
    h, mi, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mi * 60 + sec


async def trim_video_clip(
    input_path: Path,
    output_path: Path,
    *,
    start_sec: float,
    end_sec: float,
) -> Path:
    """Precisely trim one timeline clip and normalize it for concatenation."""

    start = max(0.0, float(start_sec))
    end = float(end_sec)
    if end - start < 0.2:
        raise ValueError("timeline clip must retain at least 0.2 seconds")
    source = Path(input_path)
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg()
    code, _, err = await _run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{end - start:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-avoid_negative_ts",
            "make_zero",
            "-movflags",
            "+faststart",
            str(target),
        ],
        label="timeline-trim",
    )
    if code != 0 or not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg timeline trim failed: {(err or '')[-600:]}")
    return target


async def edit_timeline_audio(
    input_path: Path,
    output_path: Path,
    *,
    start_sec: float = 0,
    end_sec: float | None = None,
    timeline_start_sec: float = 0,
    volume: float = 1,
    fade_in_sec: float = 0,
    fade_out_sec: float = 0,
) -> Path:
    """Trim and place one audio clip on the composed timeline."""
    start = max(0.0, float(start_sec))
    filters = [f"volume={max(0.0, min(2.0, float(volume))):.4f}"]
    if fade_in_sec > 0:
        filters.append(f"afade=t=in:st=0:d={max(0.01, float(fade_in_sec)):.4f}")
    if fade_out_sec > 0 and end_sec is not None:
        length = max(0.01, float(end_sec) - start)
        fade_out_start = max(0, length - float(fade_out_sec))
        fade_out_len = max(0.01, float(fade_out_sec))
        filters.append(f"afade=t=out:st={fade_out_start:.4f}:d={fade_out_len:.4f}")
    if timeline_start_sec > 0:
        delay = int(round(float(timeline_start_sec) * 1000))
        filters.append(f"adelay={delay}:all=1")
    args = [find_ffmpeg(), "-y", "-i", str(input_path), "-af", ",".join(filters)]
    if end_sec is not None:
        args[4:4] = ["-ss", f"{start:.4f}", "-to", f"{float(end_sec):.4f}"]
    elif start > 0:
        args[4:4] = ["-ss", f"{start:.4f}"]
    args += ["-ac", "2", "-ar", "48000", str(output_path)]
    code, _, err = await _run(args, label="timeline-audio-edit")
    if code != 0:
        raise RuntimeError(f"ffmpeg audio edit failed: {(err or '')[-600:]}")
    return output_path


@dataclass
class ComposeResult:
    output_path: Path
    duration_sec: float | None
    clip_count: int
    has_voice: bool
    method: str
    meta: dict[str, Any] = field(default_factory=dict)


def _srt_seconds(value: str) -> float:
    hours, minutes, rest = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(rest)


async def _video_size(path: Path) -> tuple[int, int]:
    ffprobe = find_ffprobe()
    if ffprobe:
        code, out, _ = await _run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "json",
                str(path),
            ],
            label="ffprobe-size",
        )
        if code == 0:
            try:
                stream = (json.loads(out).get("streams") or [])[0]
                return int(stream["width"]), int(stream["height"])
            except (IndexError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                pass
    return 720, 1280


async def _subtitle_cards(
    subtitle_path: Path, directory: Path, video_path: Path
) -> list[tuple[Path, float, float]]:
    """Render SRT cues as transparent PNGs for FFmpeg builds without libass."""

    from PIL import Image, ImageDraw, ImageFont

    width, height = await _video_size(video_path)
    raw = subtitle_path.read_text(encoding="utf-8-sig")
    pattern = re.compile(
        r"(?:^|\n)(?:\d+\n)?(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+"
        r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\n(.+?)(?=\n\n|\Z)",
        re.DOTALL,
    )
    font_size = max(18, min(52, width // 24))
    font = None
    for candidate in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).is_file():
            font = ImageFont.truetype(candidate, font_size)
            break
    font = font or ImageFont.load_default()
    cards: list[tuple[Path, float, float]] = []
    for index, match in enumerate(pattern.finditer(raw)):
        text = "\n".join(line.strip() for line in match.group(3).splitlines()).strip()
        if not text:
            continue
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        box = draw.multiline_textbbox((0, 0), text, font=font, align="center", spacing=6)
        text_width = box[2] - box[0]
        text_height = box[3] - box[1]
        x = max(16, (width - text_width) // 2)
        y = max(16, height - text_height - max(28, height // 16))
        padding = max(8, font_size // 3)
        draw.rounded_rectangle(
            (x - padding, y - padding, x + text_width + padding, y + text_height + padding),
            radius=padding,
            fill=(0, 0, 0, 165),
        )
        draw.multiline_text((x, y), text, font=font, fill="white", align="center", spacing=6)
        card = directory / f"subtitle_{index}.png"
        image.save(card, format="PNG")
        cards.append((card, _srt_seconds(match.group(1)), _srt_seconds(match.group(2))))
    return cards


async def _apply_timeline_layers(
    video_path: Path,
    output_path: Path,
    *,
    bgm_path: Path | None = None,
    bgm_volume: float = 0.2,
    subtitle_path: Path | None = None,
    has_voice: bool = False,
) -> None:
    """Mix optional BGM and burn optional SRT subtitles into a composed video."""

    ffmpeg = find_ffmpeg()
    with tempfile.TemporaryDirectory(prefix="bb_subtitle_cards_") as tmp:
        cards = await _subtitle_cards(subtitle_path, Path(tmp), video_path) if subtitle_path else []
        cmd: list[str] = [ffmpeg, "-y", "-i", str(video_path)]
        if bgm_path:
            cmd += ["-stream_loop", "-1", "-i", str(bgm_path)]
        first_card_input = 2 if bgm_path else 1
        for card, _start, _end in cards:
            cmd += ["-loop", "1", "-i", str(card)]
        filters: list[str] = []
        volume = max(0.0, min(1.0, float(bgm_volume)))
        audio_map = "0:a?"
        if bgm_path and has_voice:
            filters.append(
                f"[0:a:0]volume=1[voice];[1:a:0]volume={volume:.3f}[music];"
                "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[a]"
            )
            audio_map = "[a]"
        elif bgm_path:
            filters.append(f"[1:a:0]volume={volume:.3f}[a]")
            audio_map = "[a]"
        video_map = "0:v:0"
        previous = "0:v"
        for index, (_card, start, end) in enumerate(cards):
            label = f"sub{index}"
            filters.append(
                f"[{previous}][{first_card_input + index}:v]overlay=0:0:"
                f"enable='between(t,{start:.3f},{end:.3f})'[{label}]"
            )
            previous = label
            video_map = f"[{label}]"
        if filters:
            cmd += ["-filter_complex", ";".join(filters)]
        cmd += ["-map", video_map, "-map", audio_map]
        if cards:
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
        else:
            cmd += ["-c:v", "copy"]
        cmd += [
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        code, _, err = await _run(cmd, label="timeline-layers")
    if code != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg timeline layers failed: {(err or '')[-600:]}")


async def ken_burns_from_image(
    image_path: Path,
    output_path: Path,
    *,
    duration_sec: float = 5.0,
    width: int = 720,
    height: int = 1280,
    motion: str = "slow_zoom_in",
) -> Path:
    """Still image → short clip with subtle zoom/pan (for lock_original shots).

    Used when Seedance cannot run (no public remote_url) so we still get
    distinct shots instead of reusing one i2v clip twice.
    """
    image_path = Path(image_path)
    output_path = Path(output_path)
    if not image_path.is_file():
        raise FileNotFoundError(f"ken burns image missing: {image_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    dur = max(1.0, float(duration_sec))
    fps = 24
    frames = max(int(dur * fps), fps)
    # Zoom/pan expressions — keep product readable
    m = (motion or "slow_zoom_in").lower()
    if m in {"static", "cut"}:
        zoom_expr = "min(zoom+0.00015,1.08)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif m in {"pan_left", "handheld"}:
        zoom_expr = "min(zoom+0.00025,1.12)"
        x_expr = f"iw/2-(iw/zoom/2)-((on/{frames})*iw*0.06)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif m in {"pan_right", "orbit"}:
        zoom_expr = "min(zoom+0.00025,1.12)"
        x_expr = f"iw/2-(iw/zoom/2)+((on/{frames})*iw*0.06)"
        y_expr = "ih/2-(ih/zoom/2)"
    else:  # slow_zoom_in / static_push / default
        zoom_expr = "min(zoom+0.0004,1.15)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
        f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}':"
        f"d={frames}:s={width}x{height}:fps={fps},"
        f"format=yuv420p"
    )
    ffmpeg = find_ffmpeg()
    code, _, err = await _run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image_path),
            "-vf",
            vf,
            "-t",
            f"{dur:.3f}",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-an",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        label="ken-burns",
    )
    if code != 0 or not output_path.is_file():
        raise RuntimeError(f"ken burns failed: {(err or '')[-500:]}")
    return output_path


async def _concat_clips(clip_paths: list[Path], out: Path) -> None:
    """Concatenate mp4 clips. Re-encode for format safety."""
    if len(clip_paths) == 1:
        shutil.copy2(clip_paths[0], out)
        return

    ffmpeg = find_ffmpeg()
    with tempfile.TemporaryDirectory(prefix="bb_concat_") as tmp:
        tmp_dir = Path(tmp)
        list_file = tmp_dir / "list.txt"
        # Re-encode each to consistent streams first if needed — use concat demuxer
        lines = []
        for p in clip_paths:
            # escape single quotes for concat demuxer
            safe = str(p.resolve()).replace("'", "'\\''")
            lines.append(f"file '{safe}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        # Try stream copy first (fast)
        code, _, err = await _run(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(out),
            ],
            label="concat-copy",
        )
        if code == 0 and out.is_file() and out.stat().st_size > 0:
            return

        log.warning("concat_copy_failed_reencode", err=(err or "")[-400:])
        # Re-encode fallback
        code2, _, err2 = await _run(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(out),
            ],
            label="concat-reencode",
        )
        if code2 != 0 or not out.is_file():
            raise RuntimeError(f"ffmpeg concat failed: {(err2 or err)[-600:]}")


async def _mux_voice(
    video_path: Path,
    audio_path: Path,
    out: Path,
    *,
    loop_video: bool = True,
    max_duration_sec: float | None = None,
) -> None:
    """Replace / attach narration audio. Loop video to cover full voice if needed.

    If max_duration_sec is set, cap output length (align to product target).
    """
    ffmpeg = find_ffmpeg()
    # -stream_loop -1 loops input until -shortest / -t ends
    cmd: list[str] = [ffmpeg, "-y"]
    if loop_video:
        cmd += ["-stream_loop", "-1"]
    cmd += [
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "44100",
        "-ac",
        "2",
    ]
    if max_duration_sec and max_duration_sec > 0:
        cmd += ["-t", f"{max_duration_sec:.3f}"]
    else:
        cmd += ["-shortest"]
    cmd += [
        "-movflags",
        "+faststart",
        str(out),
    ]
    code, _, err = await _run(cmd, label="mux-voice")
    if code != 0 or not out.is_file():
        raise RuntimeError(f"ffmpeg mux voice failed: {(err or '')[-600:]}")


async def apply_video_overlays(
    base_path: Path,
    output_path: Path,
    overlays: list[dict[str, Any]],
) -> Path:
    """Composite overlay video clips (track 2+) on top of the base timeline.

    Each overlay spec: {path, start_sec, trim_start_sec, trim_end_sec}.
    Specs are layered in list order — later entries render on top.
    """

    if not overlays:
        shutil.copy2(base_path, output_path)
        return output_path

    width, height = await _video_size(base_path)
    args = [find_ffmpeg(), "-y", "-i", str(base_path)]
    for overlay in overlays:
        args += ["-i", str(Path(overlay["path"]))]

    filters: list[str] = []
    previous = "0:v"
    for index, overlay in enumerate(overlays, start=1):
        trim_start = max(0.0, float(overlay.get("trim_start_sec") or 0))
        trim_end = float(overlay["trim_end_sec"])
        start = max(0.0, float(overlay.get("start_sec") or 0))
        length = max(0.2, trim_end - trim_start)
        end = start + length
        chain = (
            f"[{index}:v]"
            f"trim=start={trim_start:.3f}:end={trim_end:.3f},"
            f"setpts=PTS-STARTPTS+{start:.3f}/TB,"
            f"scale={width}:{height},"
            f"format=yuva420p[ov{index}]"
        )
        filters.append(chain)
        label = f"vstack{index}" if index < len(overlays) else "vout"
        filters.append(
            f"[{previous}][ov{index}]"
            f"overlay=enable='between(t,{start:.3f},{end:.3f})'"
            f":eof_action=pass[{label}]"
        )
        previous = label

    args += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        f"[{previous}]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        str(output_path),
    ]
    code, _, err = await _run(args, label="timeline-video-overlays")
    if code != 0 or not output_path.is_file():
        raise RuntimeError(f"ffmpeg video overlay failed: {(err or '')[-600:]}")
    return output_path


async def compose_final_video(
    clip_paths: list[Path],
    output_path: Path,
    *,
    audio_path: Path | None = None,
    target_duration_sec: float | None = None,
    mute_video: bool = False,
) -> ComposeResult:
    """Build final mp4 from one+ clips, optionally mixed with TTS narration.

    If audio is longer than the visual track, the video is looped to cover the
    full voiceover (typical for short Seedance clips + long narration).
    """
    if not clip_paths:
        raise ValueError("compose_final_video requires at least one clip")

    for p in clip_paths:
        if not Path(p).is_file():
            raise FileNotFoundError(f"clip missing: {p}")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="bb_compose_") as tmp:
        tmp_dir = Path(tmp)
        concat_path = tmp_dir / "concat.mp4"
        await _concat_clips([Path(p) for p in clip_paths], concat_path)

        video_dur = await probe_duration_sec(concat_path)
        audio_dur = await probe_duration_sec(audio_path) if audio_path else None
        has_voice = bool(audio_path and Path(audio_path).is_file())

        method = "concat_only"
        # Align final length to product target when provided
        cap = float(target_duration_sec) if target_duration_sec else None
        if has_voice:
            assert audio_path is not None
            # Effective audio length after optional cap
            eff_audio = audio_dur
            if cap and audio_dur and audio_dur > cap:
                eff_audio = cap
            need_loop = True
            if video_dur and eff_audio and video_dur >= eff_audio - 0.15:
                need_loop = False
            await _mux_voice(
                concat_path,
                Path(audio_path),
                output_path,
                loop_video=need_loop,
                max_duration_sec=cap or eff_audio,
            )
            method = "concat+tts_loop" if need_loop else "concat+tts"
            if cap:
                method += f"+cap{int(cap)}s"
        else:
            if mute_video:
                ffmpeg = find_ffmpeg()
                code, _, err = await _run(
                    [
                        ffmpeg, "-y", "-i", str(concat_path),
                        "-map", "0:v:0", "-c:v", "copy", "-an",
                        str(output_path),
                    ],
                    label="mute-video-audio",
                )
                if code != 0:
                    raise RuntimeError(f"ffmpeg mute video failed: {(err or '')[-600:]}")
                method = "concat_muted"
            elif cap and video_dur and video_dur > cap + 0.2:
                ffmpeg = find_ffmpeg()
                code, _, err = await _run(
                    [
                        ffmpeg,
                        "-y",
                        "-i",
                        str(concat_path),
                        "-t",
                        f"{cap:.3f}",
                        "-c",
                        "copy",
                        str(output_path),
                    ],
                    label="trim-video",
                )
                if code != 0:
                    shutil.copy2(concat_path, output_path)
                    method = "concat_only_no_tts"
                else:
                    method = f"concat_only_cap{int(cap)}s"
            else:
                shutil.copy2(concat_path, output_path)
                method = "concat_only_no_tts"

        final_dur = await probe_duration_sec(output_path)

        return ComposeResult(
            output_path=output_path,
            duration_sec=final_dur or audio_dur or video_dur,
            clip_count=len(clip_paths),
            has_voice=has_voice,
            method=method,
            meta={
                "video_duration_sec": video_dur,
                "audio_duration_sec": audio_dur,
                "target_duration_sec": target_duration_sec,
                "capped": bool(cap),
            },
        )


async def compose_timeline(
    clip_paths: list[Path],
    output_path: Path,
    *,
    voice_path: Path | None = None,
    bgm_path: Path | None = None,
    subtitle_path: Path | None = None,
    bgm_volume: float = 0.2,
    target_duration_sec: float | None = None,
    mute_video: bool = False,
    overlay_clips: list[dict[str, Any]] | None = None,
) -> ComposeResult:
    """Render the manual timeline with optional voice, BGM, and burned subtitles.

    `overlay_clips` are video-track overlays (track 2+): dicts with
    {path, start_sec, trim_start_sec, trim_end_sec}, layered in list order.
    """

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bb_timeline_") as tmp:
        base = Path(tmp) / "base.mp4"
        result = await compose_final_video(
            clip_paths,
            base,
            audio_path=voice_path,
            target_duration_sec=target_duration_sec,
            mute_video=mute_video,
        )
        current = base
        if overlay_clips:
            overlaid = Path(tmp) / "overlaid.mp4"
            await apply_video_overlays(base, overlaid, overlay_clips)
            current = overlaid
        if bgm_path or subtitle_path:
            await _apply_timeline_layers(
                current,
                output_path,
                bgm_path=bgm_path,
                bgm_volume=bgm_volume,
                subtitle_path=subtitle_path,
                has_voice=bool(voice_path),
            )
        else:
            shutil.copy2(current, output_path)
    duration = await probe_duration_sec(output_path)
    layers = ["clips"]
    if voice_path:
        layers.append("voice")
    if overlay_clips:
        layers.append(f"overlays{len(overlay_clips)}")
    if bgm_path:
        layers.append("bgm")
    if subtitle_path:
        layers.append("subtitles")
    return ComposeResult(
        output_path=output_path,
        duration_sec=duration or result.duration_sec,
        clip_count=len(clip_paths),
        has_voice=bool(voice_path),
        method="timeline+" + "+".join(layers),
        meta={**result.meta, "layers": layers, "bgm_volume": bgm_volume},
    )
