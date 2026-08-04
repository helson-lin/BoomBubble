"""Voice Agent — real TTS synthesis (default: Tencent Cloud premium voices).

口播字数在合成前按目标时长预算裁剪，保证 TTS 时长与视频目标对齐。
"""

from __future__ import annotations

import io
import wave
from typing import Any

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.schemas.enums import ArtifactType
from boombuble.storage import get_storage
from boombuble.tts.factory import get_tts_provider
from boombuble.voice_budget import (
    compute_voice_budget,
    fit_script_package,
    fit_texts_to_budget,
    speakable_char_count,
)

log = get_logger(__name__)


def _script_package(ctx: AgentContext) -> dict[str, Any] | None:
    data = ctx.input_data or {}
    for key in ("script_package", "approved_script"):
        if isinstance(data.get(key), dict) and data[key].get("main_script"):
            return data[key]
    prior = data.get("prior_outputs") or {}
    for tname in ("compliance_review", "generate_script"):
        out = prior.get(tname) or {}
        pkg = out.get("script_package") or out.get("approved_script")
        if isinstance(pkg, dict) and pkg.get("main_script"):
            return pkg
    return None


def _segments_from_script(pkg: dict[str, Any]) -> list[str]:
    segs: list[str] = []
    for item in pkg.get("main_script") or []:
        if isinstance(item, dict) and item.get("text"):
            segs.append(str(item["text"]).strip())
        elif isinstance(item, str) and item.strip():
            segs.append(item.strip())
    if not segs and pkg.get("cta"):
        segs.append(str(pkg["cta"]))
    return segs


def _trim_wav_to_duration(audio: bytes, max_sec: float) -> bytes:
    """Hard-cap WAV length to max_sec (safety net after TTS)."""
    if max_sec <= 0:
        return audio
    try:
        with wave.open(io.BytesIO(audio), "rb") as wf:
            rate = wf.getframerate()
            nch = wf.getnchannels()
            sw = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
            max_frames = int(rate * max_sec)
            total_frames = len(frames) // (nch * sw) if nch and sw else 0
            if total_frames <= max_frames:
                return audio
            trimmed = frames[: max_frames * nch * sw]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setnchannels(nch)
            out.setsampwidth(sw)
            out.setframerate(rate)
            out.writeframes(trimmed)
        return buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        log.warning("wav_trim_failed", error=repr(exc))
        return audio


class TencentVoiceAgent(BaseAgent):
    name = "voice_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        from boombuble.pipeline_options import resolve_tts_enabled

        settings = get_settings()
        tts_on = resolve_tts_enabled(
            input_data=ctx.input_data,
            product_brief=ctx.product_brief,
        )
        if not tts_on or settings.tts_provider == "none":
            # Optional step: pipeline continues; Seedance may use generate_audio
            out = {
                "stage": "synthesize_voice",
                "message": "TTS 已跳过（可选步骤关闭；成片使用视频模型原生音频）",
                "skipped": True,
                "tts_enabled": False,
                "audio_uri": None,
                "duration_sec": None,
            }
            return AgentResult(success=True, output=out, artifacts=[])

        pkg = _script_package(ctx)
        if not pkg:
            return AgentResult(
                success=False,
                error="voice agent missing script_package from prior steps",
                retryable=True,
            )

        brief = ctx.product_brief or {}
        duration = int(brief.get("duration_sec") or settings.default_duration_sec)
        budget = compute_voice_budget(
            duration, chars_per_sec=settings.tts_chars_per_sec
        )

        # Re-fit package so voice always respects duration even if upstream skipped
        fitted_pkg, budget, fit_stats = fit_script_package(
            pkg,
            duration,
            chars_per_sec=settings.tts_chars_per_sec,
        )
        segments = _segments_from_script(fitted_pkg)
        if not segments:
            return AgentResult(
                success=False, error="script has no speakable text", retryable=False
            )
        # Double-check line list against budget
        segments = fit_texts_to_budget(segments, budget)
        if not segments:
            return AgentResult(
                success=False, error="voice budget removed all text", retryable=False
            )

        try:
            tts = get_tts_provider()
        except Exception as exc:  # noqa: BLE001
            return AgentResult(
                success=False, error=f"TTS provider init failed: {exc}", retryable=False
            )

        voice_id = str(settings.tencent_tts_voice_type)
        try:
            result = await tts.synthesize_script(
                segments,
                voice_id=voice_id,
                speed=settings.tencent_tts_speed,
                volume=settings.tencent_tts_volume,
            )
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc!r}"
            log.exception("tts_failed", job_id=str(ctx.job_id), error=err)
            return AgentResult(
                success=False,
                error=f"TTS synthesize failed: {err}",
                retryable=True,
            )

        audio_bytes = result.audio_bytes
        audio_dur = result.duration_sec
        # Safety: cap audio slightly over target (e.g. 20s → max 21.5s)
        cap = budget.duration_sec * 1.08
        if (
            result.extension == "wav"
            and audio_dur is not None
            and audio_dur > cap
        ):
            audio_bytes = _trim_wav_to_duration(audio_bytes, float(budget.duration_sec))
            audio_dur = float(budget.duration_sec)
            log.info(
                "tts_trimmed_to_target",
                target=budget.duration_sec,
                original=result.duration_sec,
            )

        storage = get_storage()
        rel = f"jobs/{ctx.job_id}/v{ctx.version}/voice/narration.{result.extension}"
        uri = await storage.put_bytes(
            rel, audio_bytes, content_type=result.content_type
        )
        spoken_chars = sum(speakable_char_count(s) for s in segments)
        meta = {
            "provider": result.provider,
            "voice_id": result.voice_id,
            "duration_sec": audio_dur,
            "target_duration_sec": budget.duration_sec,
            "content_type": result.content_type,
            "extension": result.extension,
            "text": " ".join(segments),
            "segments": segments,
            "spoken_chars": spoken_chars,
            "voice_budget": budget.to_dict(),
            "fit_stats": fit_stats,
            "tts_meta": result.meta,
            "mode": "live",
        }
        meta_uri = await _put_json(ctx, "voice/meta.json", meta)
        await _put_json(ctx, "voice/script_fitted.json", fitted_pkg)

        out = {
            "stage": "synthesize_voice",
            "message": (
                f"TTS 完成 · {spoken_chars}字/{budget.duration_sec}s · "
                f"音频~{audio_dur or '?'}s · voice={result.voice_id}"
            ),
            "provider": result.provider,
            "voice_id": result.voice_id,
            "duration_sec": audio_dur,
            "target_duration_sec": budget.duration_sec,
            "spoken_chars": spoken_chars,
            "audio_uri": uri,
            "text_preview": " ".join(segments)[:120],
            "segment_count": len(segments),
            "voice_budget": budget.to_dict(),
            "fit_stats": fit_stats,
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.AUDIO.value,
                    uri,
                    summary=out["message"],
                    preview={
                        "provider": result.provider,
                        "voice_id": result.voice_id,
                        "duration_sec": audio_dur,
                        "target_duration_sec": budget.duration_sec,
                        "spoken_chars": spoken_chars,
                        "text": " ".join(segments)[:200],
                        "meta_uri": meta_uri,
                    },
                )
            ],
        )
