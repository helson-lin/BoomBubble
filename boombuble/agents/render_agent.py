"""Render Agent — Volcengine Seedance image-to-video + FFmpeg final compose with TTS.

Pipeline:
1. Generate i2v clips from Seedream images (Seedance 2.0 mini: 4–15s each)
2. Concat clips and mix TTS narration.wav into final.mp4 (loop video if shorter)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.compose import (
    compose_final_video,
    ken_burns_from_image,
    probe_duration_sec,
)
from boombuble.media.download import download_bytes
from boombuble.media.factory import get_video_client
from boombuble.provider_config import effective_config, get_default_provider
from boombuble.schemas.enums import ArtifactType
from boombuble.storage import get_storage

log = get_logger(__name__)

# Seedance 2.0 mini official range
_SEEDANCE_MIN_DUR = 4
_SEEDANCE_MAX_DUR = 15


def _assets(ctx: AgentContext) -> list[dict[str, Any]]:
    data = ctx.input_data or {}
    prior = data.get("prior_outputs") or {}
    asset_out = prior.get("process_assets") or {}
    images = asset_out.get("images") or data.get("images") or []
    if images:
        return list(images)
    man = asset_out.get("assets_manifest") or data.get("assets_manifest") or {}
    return list(man.get("images") or [])


def _storyboard_shots(ctx: AgentContext) -> list[dict[str, Any]]:
    data = ctx.input_data or {}
    if isinstance(data.get("storyboard"), dict):
        return list((data["storyboard"] or {}).get("shots") or [])
    prior = data.get("prior_outputs") or {}
    sb = (prior.get("generate_storyboard") or {}).get("storyboard") or {}
    if isinstance(sb, dict):
        return list(sb.get("shots") or [])
    return []


def _public_image_url(item: dict[str, Any]) -> str | None:
    """Seedance needs a reachable URL — prefer remote_url from Seedream."""
    url = item.get("remote_url")
    if isinstance(url, str) and url.startswith("http"):
        return url
    return None


def _local_image_path(item: dict[str, Any], storage) -> Path | None:
    uri = item.get("local_uri")
    if not uri:
        return None
    p = storage.resolve_local_path(str(uri))
    if p and p.is_file():
        return p
    return None


def _shot_duration_sec(
    item: dict[str, Any],
    shot_map: dict[str, dict[str, Any]],
    *,
    default: float,
) -> float:
    sid = str(item.get("shot_id") or "")
    sb = shot_map.get(sid) or {}
    for src in (item, sb):
        try:
            start = float(src.get("start"))  # type: ignore[arg-type]
            end = float(src.get("end"))  # type: ignore[arg-type]
            if end > start > 0 or (start >= 0 and end > start):
                return max(1.0, end - start)
        except (TypeError, ValueError):
            continue
    return default


def _select_distinct_shots(
    images: list[dict[str, Any]],
    *,
    max_clips: int,
) -> list[dict[str, Any]]:
    """One entry per shot_id; never reuse the same frame for two i2v/ken-burns clips.

    Prefer keeping all storyboard frames (order preserved). Previously we took
    ceil(target/clip_dur) and modulo-cycled candidates, which duplicated the only
    Seedance-capable frame (e.g. s2 twice → near-identical concat).
    """
    if max_clips <= 0:
        return []
    selected: list[dict[str, Any]] = []
    seen_shots: set[str] = set()
    seen_urls: set[str] = set()
    for img in images:
        sid = str(img.get("shot_id") or "").strip()
        url = _public_image_url(img) or ""
        local = str(img.get("local_uri") or "")
        # Skip pure duplicates of same shot_id
        if sid and sid in seen_shots:
            continue
        # Skip same remote image used under different ids
        if url and url in seen_urls:
            continue
        # Need either public URL (Seedance) or local file (Ken Burns)
        if not url and not local:
            continue
        if sid:
            seen_shots.add(sid)
        if url:
            seen_urls.add(url)
        selected.append(img)
        if len(selected) >= max_clips:
            break
    return selected


def _allocate_clip_durations(
    items: list[dict[str, Any]],
    shot_map: dict[str, dict[str, Any]],
    *,
    target_sec: int,
    seedance_default: int,
) -> list[int]:
    """Per-shot durations that sum ~target; Seedance clips clamped to [4,15]."""
    n = len(items)
    if n == 0:
        return []
    raw: list[float] = []
    for it in items:
        raw.append(
            _shot_duration_sec(it, shot_map, default=target_sec / n)
        )
    # Normalize to target length
    total = sum(raw) or float(target_sec)
    scale = float(target_sec) / total if total > 0 else 1.0
    scaled = [max(1.0, r * scale) for r in raw]
    # If only one clip and it's Seedance-capable, prefer longer single take
    if n == 1 and _public_image_url(items[0]):
        return [max(_SEEDANCE_MIN_DUR, min(_SEEDANCE_MAX_DUR, int(round(target_sec))))]

    out: list[int] = []
    for i, (it, sec) in enumerate(zip(items, scaled, strict=False)):
        if _public_image_url(it):
            # Seedance range
            d = int(round(sec))
            d = max(_SEEDANCE_MIN_DUR, min(_SEEDANCE_MAX_DUR, d))
        else:
            # Ken Burns: allow shorter cuts
            d = int(round(sec))
            d = max(2, min(_SEEDANCE_MAX_DUR, d))
        out.append(d)
    # Prefer default seedance length when allocation collapsed
    if all(x == 0 for x in out):
        return [seedance_default] * n
    return out


def _clip_prompt(
    item: dict[str, Any],
    product_name: str,
    *,
    generate_audio: bool = False,
    override: str | None = None,
) -> str:
    """Compile per-shot camera template into a constrained Seedance prompt.

    Video layer executes storyboard template fields — does not re-select style.
    Optional `override` comes from dashboard regenerate (full prompt replace).
    """
    if override and override.strip():
        return override.strip()

    from boombuble.templates import camera_preset

    subtitle = item.get("subtitle") or product_name
    motion = item.get("motion") or "slow_zoom_in"
    vtype = item.get("visual_type") or "product"
    camera = item.get("camera")
    i2v_hint = str(item.get("i2v_hint") or "").strip()
    if not i2v_hint and camera:
        i2v_hint = camera_preset(str(camera)).get("i2v") or ""
    fidelity = str(item.get("fidelity") or item.get("shot_fidelity") or "hybrid")

    lock = (
        f"【产品外形锁定】必须与参考图中的{product_name}为同一商品，"
        "禁止改外形/换型号/乱加接口与 logo。"
    )
    if fidelity in {"lock_original", "strict", "original"}:
        lock += "本镜优先静态展示与微动，禁止夸张变形运镜。"

    cam_part = i2v_hint or f"镜头运动{motion}"
    base = (
        f"电商竖屏 9:16 短视频镜头，商品{product_name}，镜头类型{vtype}。"
        f"{lock}"
        f"运镜：{cam_part}。"
        f"画面语义：{subtitle}。"
        "无字幕条、无水印、无真人假脸数字人；产品主体清晰。"
    )
    if generate_audio:
        # Seedance: put spoken lines in quotes for better native VO
        line = str(subtitle).strip()
        if line and not (line.startswith('"') or line.startswith("“")):
            line = f"“{line}”"
        base += (
            f"旁白口播{line}，语速自然，带轻微环境音与产品质感音效，"
            "无嘈杂背景人声。"
        )
    return base


def _voice_uri(ctx: AgentContext) -> str | None:
    """External TTS uri only when voice step actually produced audio."""
    data = ctx.input_data or {}
    prior = data.get("prior_outputs") or {}
    voice = prior.get("synthesize_voice") or {}
    if voice.get("skipped"):
        return None
    if isinstance(data.get("audio_uri"), str) and data["audio_uri"]:
        return str(data["audio_uri"])
    uri = voice.get("audio_uri")
    if isinstance(uri, str) and uri:
        return uri
    return None


def _target_duration(ctx: AgentContext) -> int:
    brief = ctx.product_brief or {}
    try:
        return int(brief.get("duration_sec") or get_settings().default_duration_sec)
    except (TypeError, ValueError):
        return get_settings().default_duration_sec


def _seedance_duration(settings) -> int:
    """Clamp configured clip duration into Seedance 2.0 mini range [4, 15]."""
    d = int(settings.volc_video_duration_sec)
    return max(_SEEDANCE_MIN_DUR, min(_SEEDANCE_MAX_DUR, d))


def _clip_count_for_target(target_sec: int, clip_sec: int, max_clips: int) -> int:
    """Choose how many i2v clips to generate to better cover target length."""
    if max_clips <= 0:
        return 0
    if clip_sec <= 0:
        return 1
    need = max(1, (target_sec + clip_sec - 1) // clip_sec)
    return max(1, min(max_clips, need))


class VolcRenderAgent(BaseAgent):
    name = "render_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        settings = get_settings()
        video_provider = get_default_provider("video", settings.video_provider)
        if video_provider not in {"volcengine", "minimax", "apimart"}:
            return AgentResult(
                success=False,
                error=f"video_provider={video_provider} not supported",
                retryable=False,
            )

        images = _assets(ctx)
        if not images:
            return AgentResult(
                success=False,
                error="render missing images from process_assets",
                retryable=True,
            )

        target_sec = _target_duration(ctx)
        clip_dur_default = _seedance_duration(settings)
        max_clips = settings.volc_max_video_clips

        if max_clips == 0:
            doc = {
                "note": "volc_max_video_clips=0, skip i2v",
                "images": images,
            }
            uri = await _put_json(ctx, "render/final.placeholder.json", doc)
            return AgentResult(
                success=True,
                output={"stage": "compose_video", "message": "跳过视频生成", "clips": []},
                artifacts=[
                    _artifact(ArtifactType.VIDEO.value, uri, summary="跳过 i2v", preview=doc)
                ],
            )

        # One clip per distinct storyboard frame — never modulo-reuse the same image
        selected = _select_distinct_shots(images, max_clips=max_clips)
        if not selected:
            return AgentResult(
                success=False,
                error=(
                    "no usable frames for video: need Seedream remote_url "
                    "and/or local_uri from process_assets"
                ),
                retryable=True,
            )

        shot_map = {
            str(s.get("shot_id")): s
            for s in _storyboard_shots(ctx)
            if s.get("shot_id")
        }
        # Merge storyboard motion/camera onto asset rows when missing
        for it in selected:
            sb = shot_map.get(str(it.get("shot_id") or ""))
            if not sb:
                continue
            for k in (
                "start",
                "end",
                "camera",
                "i2v_hint",
                "fidelity",
                "motion",
                "role",
            ):
                if it.get(k) in (None, "") and sb.get(k) is not None:
                    it[k] = sb[k]

        durations = _allocate_clip_durations(
            selected,
            shot_map,
            target_sec=target_sec,
            seedance_default=clip_dur_default,
        )

        from boombuble.pipeline_options import (
            resolve_seedance_generate_audio,
            resolve_tts_enabled,
            resolve_video_model,
        )

        brief = ctx.product_brief or {}
        product_name = str(brief.get("product_name") or "商品")
        data_in = ctx.input_data or {}
        video_prompt_global = (
            str(data_in["video_prompt"]).strip()
            if data_in.get("video_prompt")
            else ""
        )
        video_prompts_map = (
            data_in.get("video_prompts")
            if isinstance(data_in.get("video_prompts"), dict)
            else {}
        )
        video_model = resolve_video_model(
            input_data=ctx.input_data,
            product_brief=brief,
        )
        video_model = str(
            effective_config(video_provider, "video").get("default_model") or video_model
        )
        tts_on = resolve_tts_enabled(
            input_data=ctx.input_data, product_brief=brief
        )
        gen_audio = resolve_seedance_generate_audio(
            tts_enabled=tts_on, input_data=ctx.input_data
        )
        client = get_video_client(video_provider)
        storage = get_storage()
        clips: list[dict[str, Any]] = []
        artifacts: list[dict[str, Any]] = []
        local_clip_paths: list[Path] = []

        shot_errors: list[str] = []

        async def _append_seedance_clip(
            *,
            item: dict[str, Any],
            i: int,
            shot_id: str,
            file_shot: str,
            this_dur: int,
            image_url: str,
        ) -> bool:
            per = ""
            if video_prompts_map and video_prompts_map.get(shot_id):
                per = str(video_prompts_map[shot_id]).strip()
            prompt = _clip_prompt(
                item,
                product_name,
                generate_audio=gen_audio,
                override=per or video_prompt_global or None,
            )
            try:
                result = await client.generate_i2v(
                    image_url=image_url,
                    prompt=prompt,
                    duration=this_dur,
                    ratio=settings.volc_video_ratio,
                    resolution=settings.volc_video_resolution,
                    generate_audio=gen_audio,
                    model=video_model,
                )
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc!r}"
                log.exception("video_gen_failed", shot=shot_id, error=err)
                err_s = f"{exc!r}"
                if (
                    "ModelNotOpen" in err_s
                    or "NotFound" in err_s
                    or "not activated" in err_s.lower()
                ):
                    raise RuntimeError(f"__model_not_open__:{err_s[:240]}") from exc
                shot_errors.append(f"{shot_id}: {err}")
                return False

            if not result.video_url:
                shot_errors.append(f"{shot_id}: video task no url")
                return False
            try:
                video_bytes = await download_bytes(result.video_url, timeout=180.0)
            except Exception as exc:  # noqa: BLE001
                shot_errors.append(f"{shot_id}: download {exc!r}")
                return False

            path = urlparse(result.video_url).path
            ext = "mp4"
            if path.endswith(".webm"):
                ext = "webm"
            elif path.endswith(".mov"):
                ext = "mov"
            rel = f"jobs/{ctx.job_id}/v{ctx.version}/video/clip_{file_shot}.{ext}"
            local_uri = await storage.put_bytes(
                rel,
                video_bytes,
                content_type=f"video/{ext if ext != 'mp4' else 'mp4'}",
            )
            local_path = storage.resolve_local_path(local_uri)
            actual_dur = None
            if local_path and local_path.is_file():
                local_clip_paths.append(local_path)
                actual_dur = await probe_duration_sec(local_path)

            clips.append(
                {
                    "shot_id": shot_id,
                    "index": i,
                    "task_id": result.task_id,
                    "remote_url": result.video_url,
                    "local_uri": local_uri,
                    "image_url": image_url,
                    "prompt": prompt,
                    "model": result.model,
                    "method": "seedance_i2v",
                    "requested_duration_sec": this_dur,
                    "duration_sec": actual_dur or float(this_dur),
                    "visual_type": item.get("visual_type"),
                    "role": item.get("role"),
                }
            )
            artifacts.append(
                _artifact(
                    ArtifactType.VIDEO.value,
                    local_uri,
                    summary=(
                        f"Seedance 片段 {shot_id} · "
                        f"{actual_dur or this_dur:.1f}s"
                    ),
                    preview={
                        "task_id": result.task_id,
                        "remote_url": result.video_url,
                        "model": result.model,
                        "duration_sec": actual_dur or this_dur,
                        "kind": "clip",
                        "method": "seedance_i2v",
                        "shot_id": shot_id,
                        "prompt": prompt,
                    },
                    variant_index=i,
                )
            )
            return True

        async def _append_ken_burns(
            *,
            item: dict[str, Any],
            i: int,
            shot_id: str,
            file_shot: str,
            this_dur: int,
            local_img: Path,
        ) -> bool:
            try:
                rel = f"jobs/{ctx.job_id}/v{ctx.version}/video/clip_{file_shot}.mp4"
                if hasattr(storage, "root"):
                    out_path = Path(storage.root) / rel  # type: ignore[attr-defined]
                else:
                    out_path = Path(f"/tmp/boombuble_{ctx.job_id}_{file_shot}.mp4")
                motion = str(item.get("motion") or "slow_zoom_in")
                await ken_burns_from_image(
                    local_img,
                    out_path,
                    duration_sec=float(this_dur),
                    motion=motion,
                )
                if hasattr(storage, "root") and str(out_path.resolve()).startswith(
                    str(Path(storage.root).resolve())  # type: ignore[attr-defined]
                ):
                    local_uri = f"file://{out_path.resolve()}"
                else:
                    local_uri = await storage.put_bytes(
                        rel, out_path.read_bytes(), content_type="video/mp4"
                    )
                    resolved = storage.resolve_local_path(local_uri)
                    if resolved:
                        out_path = resolved
                actual_dur = await probe_duration_sec(out_path)
                local_clip_paths.append(out_path)
                prompt = (
                    f"[ken_burns] shot={shot_id} motion={motion} "
                    f"from local still (distinct frame, not Seedance reuse)"
                )
                clips.append(
                    {
                        "shot_id": shot_id,
                        "index": i,
                        "task_id": None,
                        "remote_url": None,
                        "local_uri": local_uri,
                        "image_url": None,
                        "local_image": str(local_img),
                        "prompt": prompt,
                        "model": "ffmpeg_ken_burns",
                        "method": "ken_burns",
                        "requested_duration_sec": this_dur,
                        "duration_sec": actual_dur or float(this_dur),
                        "visual_type": item.get("visual_type"),
                        "role": item.get("role"),
                    }
                )
                artifacts.append(
                    _artifact(
                        ArtifactType.VIDEO.value,
                        local_uri,
                        summary=(
                            f"Ken Burns {shot_id} · "
                            f"{actual_dur or this_dur:.1f}s · 原图动效"
                        ),
                        preview={
                            "duration_sec": actual_dur or this_dur,
                            "kind": "clip",
                            "method": "ken_burns",
                            "motion": motion,
                        },
                        variant_index=i,
                    )
                )
                return True
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc!r}"
                log.exception("ken_burns_failed", shot=shot_id, error=err)
                shot_errors.append(f"{shot_id}: ken_burns {err}")
                return False

        for i, item in enumerate(selected):
            shot_id = str(item.get("shot_id") or f"s{i + 1}")
            file_shot = f"{shot_id}_{i}"
            this_dur = durations[i] if i < len(durations) else clip_dur_default
            image_url = _public_image_url(item)
            local_img = _local_image_path(item, storage)

            used = False
            if image_url:
                try:
                    used = await _append_seedance_clip(
                        item=item,
                        i=i,
                        shot_id=shot_id,
                        file_shot=file_shot,
                        this_dur=this_dur,
                        image_url=image_url,
                    )
                except RuntimeError as exc:
                    msg = str(exc)
                    if msg.startswith("__model_not_open__:"):
                        return await self._degrade_with_images(
                            ctx,
                            images,
                            provider=video_provider,
                            reason=(
                                f"Seedance 模型未开通或不可用 ({video_model}). "
                                f"请在火山方舟控制台开通视频生成模型。"
                                f"详情: {msg.split(':', 1)[-1]}"
                            ),
                        )
                    raise
                if not used and local_img:
                    log.warning("i2v_fallback_ken_burns", shot=shot_id)
                    used = await _append_ken_burns(
                        item=item,
                        i=i,
                        shot_id=shot_id,
                        file_shot=file_shot,
                        this_dur=this_dur,
                        local_img=local_img,
                    )
            elif local_img:
                used = await _append_ken_burns(
                    item=item,
                    i=i,
                    shot_id=shot_id,
                    file_shot=file_shot,
                    this_dur=this_dur,
                    local_img=local_img,
                )
            else:
                shot_errors.append(
                    f"{shot_id}: no remote_url and no local image"
                )

            if not used and image_url and not local_img:
                # already recorded in shot_errors
                pass

        if not clips:
            joined = "; ".join(shot_errors[:3])
            if any(
                x in joined
                for x in ("ReadTimeout", "Timeout", "ConnectError", "ReadError", "network failed")
            ):
                return await self._degrade_with_images(
                    ctx,
                    images,
                    provider=video_provider,
                    reason=f"Seedance 网络超时/失败，已降级为仅生图。详情: {joined[:300]}",
                )
            return AgentResult(
                success=False,
                error=f"Seedance 视频全部失败: {joined}",
                retryable=True,
            )

        # --- FFmpeg compose: concat; mux external TTS only when enabled ---
        voice_uri = _voice_uri(ctx) if tts_on else None
        audio_path: Path | None = None
        if tts_on and voice_uri:
            audio_path = storage.resolve_local_path(voice_uri)
            if audio_path is None or not audio_path.is_file():
                log.warning("voice_uri_unreadable", uri=voice_uri)
                audio_path = None

        final_uri = None
        compose_meta: dict[str, Any] = {}
        if local_clip_paths:
            final_rel = f"jobs/{ctx.job_id}/v{ctx.version}/video/final.mp4"
            if hasattr(storage, "root"):
                final_path = Path(storage.root) / final_rel  # type: ignore[attr-defined]
                final_path.parent.mkdir(parents=True, exist_ok=True)
            else:
                final_path = Path(f"/tmp/boombuble_{ctx.job_id}_final.mp4")

            try:
                composed = await compose_final_video(
                    local_clip_paths,
                    final_path,
                    audio_path=audio_path,
                    target_duration_sec=float(target_sec),
                )
                if hasattr(storage, "root") and str(composed.output_path.resolve()).startswith(
                    str(Path(storage.root).resolve())  # type: ignore[attr-defined]
                ):
                    final_uri = f"file://{composed.output_path.resolve()}"
                else:
                    data = composed.output_path.read_bytes()
                    final_uri = await storage.put_bytes(
                        final_rel, data, content_type="video/mp4"
                    )
                compose_meta = {
                    "method": composed.method,
                    "duration_sec": composed.duration_sec,
                    "has_voice": composed.has_voice,
                    "clip_count": composed.clip_count,
                    **composed.meta,
                }
                artifacts.insert(
                    0,
                    _artifact(
                        ArtifactType.VIDEO.value,
                        final_uri,
                        summary=(
                            f"成片 final.mp4 · {composed.duration_sec or '?'}s"
                            f"{' · 含 TTS 口播' if composed.has_voice else ' · 无口播'}"
                        ),
                        preview={
                            "kind": "final",
                            "method": composed.method,
                            "duration_sec": composed.duration_sec,
                            "has_voice": composed.has_voice,
                            "clip_count": composed.clip_count,
                        },
                        variant_index=0,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("compose_failed", error=repr(exc))
                compose_meta = {"error": repr(exc), "has_voice": bool(audio_path)}
                # Continue with raw clips as primary

        # Cover from first source image if present
        cover_uri = None
        first_img = images[0].get("local_uri") if images else None
        if first_img:
            cover_uri = first_img
            artifacts.append(
                _artifact(
                    ArtifactType.COVER.value,
                    first_img,
                    summary="封面（首张生图）",
                    preview={"from": "process_assets", "kind": "image"},
                )
            )
            # Also expose remaining generated images as covers for dashboard preview
            for j, img in enumerate(images[1:], start=1):
                uri = img.get("local_uri")
                if not uri:
                    continue
                artifacts.append(
                    _artifact(
                        ArtifactType.COVER.value,
                        uri,
                        summary=f"参考/生图 {img.get('shot_id') or j}",
                        preview={
                            "from": "process_assets",
                            "kind": "image",
                            "shot_id": img.get("shot_id"),
                            "remote_url": img.get("remote_url"),
                        },
                        variant_index=j,
                    )
                )

        if compose_meta.get("error"):
            voice_note = f"成片合成失败: {compose_meta['error'][:80]}"
        elif tts_on and compose_meta.get("has_voice"):
            voice_note = "已混入外部 TTS 口播"
        elif tts_on:
            voice_note = "TTS 开启但未找到口播文件"
        elif gen_audio:
            voice_note = "Seedance 原生有声（TTS 关闭）"
        else:
            voice_note = "无外部 TTS · 视频模型未开 generate_audio"
        methods = {str(c.get("method") or "?") for c in clips}
        msg = (
            f"合成 {len(clips)} 镜（{', '.join(sorted(methods))}）· "
            f"{video_model} · {settings.volc_video_ratio} · {voice_note}"
        )
        if shot_errors:
            msg += f"（{len(shot_errors)} 镜失败已跳过）"
        if compose_meta.get("duration_sec"):
            msg += f" · 成片 ~{compose_meta['duration_sec']:.1f}s"

        timeline = {
            "provider": video_provider,
            "model": video_model,
            "ratio": settings.volc_video_ratio,
            "requested_clip_durations_sec": durations,
            "target_duration_sec": target_sec,
            "selected_shot_ids": [c.get("shot_id") for c in clips],
            "clips": clips,
            "errors": shot_errors,
            "cover_uri": cover_uri,
            "voice_uri": voice_uri,
            "final_uri": final_uri,
            "compose": compose_meta,
            "tts_enabled": tts_on,
            "generate_audio": gen_audio,
            "note": (
                "每镜独立成片后拼接；原图锁定镜用 Ken Burns，"
                "有 remote_url 的镜走 Seedance i2v。禁止同一帧复用两次。"
            ),
        }
        tl_uri = await _put_json(ctx, "render/timeline.json", timeline)

        primary = final_uri or (clips[0]["local_uri"] if clips else tl_uri)
        out = {
            "stage": "compose_video",
            "message": msg,
            "provider": video_provider,
            "model": video_model,
            "video_model": video_model,
            "clip_count": len(clips),
            "clips": clips,
            "errors": shot_errors,
            "primary_video_uri": primary,
            "final_uri": final_uri,
            "voice_uri": voice_uri,
            "tts_enabled": tts_on,
            "generate_audio": gen_audio,
            "compose": compose_meta,
            "timeline": timeline,
        }
        artifacts.insert(
            0 if not final_uri else 1,
            _artifact(
                ArtifactType.TIMELINE.value,
                tl_uri,
                summary=out["message"],
                preview={
                    "clips": len(clips),
                    "model": video_model,
                    "has_voice": compose_meta.get("has_voice"),
                    "final_duration_sec": compose_meta.get("duration_sec"),
                },
            ),
        )
        return AgentResult(success=True, output=out, artifacts=artifacts)

    async def _degrade_with_images(
        self,
        ctx: AgentContext,
        images: list[dict[str, Any]],
        *,
        provider: str,
        reason: str,
    ) -> AgentResult:
        doc = {
            "provider": provider,
            "mode": "image_only_degraded",
            "reason": reason,
            "images": images,
            "note": "视频模型未就绪，仅打包生图产物",
        }
        uri = await _put_json(ctx, "render/final.degraded.json", doc)
        arts = [
            _artifact(
                ArtifactType.VIDEO.value,
                uri,
                summary="视频降级：仅生图（请开通 Seedance）",
                preview=doc,
            )
        ]
        for j, img in enumerate(images):
            local = img.get("local_uri")
            if not local:
                continue
            arts.append(
                _artifact(
                    ArtifactType.COVER.value,
                    local,
                    summary=f"生图 {img.get('shot_id') or j + 1}",
                    preview={"from": "process_assets", "kind": "image"},
                    variant_index=j,
                )
            )
        return AgentResult(
            success=True,
            output={
                "stage": "compose_video",
                "message": f"视频降级：{reason[:120]}",
                "provider": provider,
                "degraded": True,
                "clip_count": 0,
                "images": images,
            },
            artifacts=arts,
        )
