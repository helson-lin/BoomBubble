"""Evidence-based pipeline QA and truthful variant manifests.

These agents intentionally avoid generative provider calls. QA evaluates facts
already measured by the render/compliance stages, while variants describe
traceable alternatives over a completed source without pretending that new
media was rendered.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _put_json
from boombuble.schemas.enums import ArtifactType, TaskName

CheckStatus = Literal["pass", "fail", "warn"]
_VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}


def _artifact(
    artifact_type: str,
    uri: str,
    *,
    summary: str,
    preview: dict[str, Any],
    source: str,
) -> dict[str, Any]:
    return {
        "artifact_type": artifact_type,
        "uri": uri,
        "variant_index": 0,
        "metadata": {
            "summary": summary,
            "preview": preview,
            "source": source,
        },
    }


def _prior(ctx: AgentContext, task_name: TaskName) -> dict[str, Any]:
    prior = (ctx.input_data or {}).get("prior_outputs") or {}
    output = prior.get(task_name.value) or {}
    return output if isinstance(output, dict) else {}


def _video_source(compose: dict[str, Any]) -> str:
    for key in ("final_uri", "primary_video_uri"):
        value = compose.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for clip in compose.get("clips") or []:
        if not isinstance(clip, dict):
            continue
        value = clip.get("local_uri") or clip.get("remote_url")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _is_video_uri(uri: str) -> bool:
    return Path(urlparse(uri).path).suffix.lower() in _VIDEO_SUFFIXES


def _measured_duration(compose: dict[str, Any]) -> tuple[float | None, str]:
    metadata = compose.get("compose") or {}
    if isinstance(metadata, dict):
        try:
            duration = float(metadata.get("duration_sec"))
            if duration > 0:
                return duration, "compose.duration_sec"
        except (TypeError, ValueError):
            pass

    durations: list[float] = []
    for clip in compose.get("clips") or []:
        if not isinstance(clip, dict):
            continue
        try:
            value = float(clip.get("duration_sec"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            durations.append(value)
    if durations:
        return sum(durations), "sum(compose.clips.duration_sec)"
    return None, "unavailable"


def _check(
    check_id: str,
    status: CheckStatus,
    *,
    expected: Any,
    observed: Any,
    evidence_source: str,
    action: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "status": status,
        "expected": expected,
        "observed": observed,
        "evidence_source": evidence_source,
        "action": action,
    }


def _score(status: CheckStatus) -> float:
    return {"pass": 100.0, "warn": 70.0, "fail": 0.0}[status]


class DeterministicQAAgent(BaseAgent):
    """Evaluate pipeline evidence without inventing audiovisual observations."""

    name = "qa_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        compose = _prior(ctx, TaskName.COMPOSE_VIDEO)
        compliance = _prior(ctx, TaskName.COMPLIANCE_REVIEW)
        script = _prior(ctx, TaskName.GENERATE_SCRIPT)
        storyboard = _prior(ctx, TaskName.GENERATE_STORYBOARD)
        source_uri = _video_source(compose)
        checks: list[dict[str, Any]] = []

        source_ok = bool(source_uri and _is_video_uri(source_uri))
        checks.append(
            _check(
                "video_source",
                "pass" if source_ok else "fail",
                expected="completed .mp4/.mov/.webm artifact",
                observed=source_uri or None,
                evidence_source="compose_video output",
                action=(
                    "重新运行视频合成，确保输出真实视频文件。" if not source_ok else ""
                ),
            )
        )

        compose_meta = compose.get("compose") or {}
        compose_error = (
            str(compose_meta.get("error") or "") if isinstance(compose_meta, dict) else ""
        )
        checks.append(
            _check(
                "compose_result",
                "fail" if compose_error else "pass",
                expected="no compose error",
                observed=compose_error or "completed",
                evidence_source="compose_video.compose.error",
                action="检查 FFmpeg 输入、音轨和存储权限后重新合成。" if compose_error else "",
            )
        )

        expected_duration = float((ctx.product_brief or {}).get("duration_sec") or 20)
        actual_duration, duration_source = _measured_duration(compose)
        tolerance = max(1.0, expected_duration * 0.1)
        if actual_duration is None:
            duration_status: CheckStatus = "warn"
        elif abs(actual_duration - expected_duration) <= tolerance:
            duration_status = "pass"
        else:
            duration_status = "fail"
        checks.append(
            _check(
                "duration",
                duration_status,
                expected={"seconds": expected_duration, "tolerance_seconds": tolerance},
                observed=actual_duration,
                evidence_source=duration_source,
                action=(
                    "按目标时长重新裁切或合成视频。"
                    if duration_status == "fail"
                    else "确认媒体探测数据后再发布。"
                    if duration_status == "warn"
                    else ""
                ),
            )
        )

        clips = [item for item in compose.get("clips") or [] if isinstance(item, dict)]
        clip_errors = [str(item) for item in compose.get("errors") or [] if item]
        visual_status: CheckStatus = "pass"
        if not clips:
            visual_status = "fail"
        elif clip_errors:
            visual_status = "warn"
        checks.append(
            _check(
                "visual_coverage",
                visual_status,
                expected="at least one rendered clip and no skipped shots",
                observed={"clip_count": len(clips), "errors": clip_errors},
                evidence_source="compose_video.clips/errors",
                action=(
                    "补齐缺失镜头后重新合成。"
                    if visual_status == "fail"
                    else "复核被跳过的镜头，必要时单独重跑。"
                    if visual_status == "warn"
                    else ""
                ),
            )
        )

        timeline = compose.get("timeline") or {}
        ratio = timeline.get("ratio") if isinstance(timeline, dict) else None
        checks.append(
            _check(
                "aspect_ratio",
                "pass" if ratio == "9:16" else "warn",
                expected="9:16",
                observed=ratio,
                evidence_source="compose_video.timeline.ratio (declared)",
                action="确认平台画幅要求；当前证据不是解码测量值。" if ratio != "9:16" else "",
            )
        )

        tts_enabled = bool(compose.get("tts_enabled"))
        native_audio = bool(compose.get("generate_audio"))
        has_voice = bool(compose_meta.get("has_voice")) if isinstance(compose_meta, dict) else False
        if tts_enabled:
            audio_status: CheckStatus = "pass" if has_voice else "fail"
            audio_observed: Any = {"tts_enabled": True, "has_voice": has_voice}
            audio_action = "重新生成或混入口播音轨。" if not has_voice else ""
        elif native_audio:
            audio_status = "warn"
            audio_observed = {"native_audio_requested": True, "stream_measured": False}
            audio_action = "发布前试听并确认原生音轨；当前仅有生成请求证据。"
        else:
            audio_status = "pass"
            audio_observed = {"audio_required": False}
            audio_action = ""
        checks.append(
            _check(
                "audio",
                audio_status,
                expected="requested audio is evidenced; otherwise audio is optional",
                observed=audio_observed,
                evidence_source="compose_video flags/compose.has_voice",
                action=audio_action,
            )
        )

        approved = compliance.get("approved")
        risk = str(compliance.get("risk_level") or "unknown").lower()
        degraded = bool(compliance.get("degraded"))
        if approved is False or risk == "high":
            compliance_status: CheckStatus = "fail"
        elif degraded:
            compliance_status = "warn"
        elif approved is True or risk in {"low", "medium"}:
            # The current production compliance output records risk_level but
            # not its internal approved flag. A successful upstream task with
            # a non-high risk is therefore the strongest persisted evidence.
            compliance_status = "pass"
        else:
            compliance_status = "warn"
        checks.append(
            _check(
                "compliance",
                compliance_status,
                expected="approved and not high risk",
                observed={
                    "approved": approved,
                    "risk_level": risk,
                    "degraded": degraded,
                },
                evidence_source="compliance_review output",
                action=(
                    "修订高风险文案并重新合规审核。"
                    if compliance_status == "fail"
                    else "合规审核使用了降级结果或缺少明确结论，发布前需人工复核。"
                    if compliance_status == "warn"
                    else ""
                ),
            )
        )

        script_package = script.get("script_package") or {}
        hooks = script_package.get("hooks") if isinstance(script_package, dict) else None
        shots = (storyboard.get("storyboard") or {}).get("shots") or []
        hook_status: CheckStatus = "pass" if hooks and shots else "warn"
        checks.append(
            _check(
                "creative_structure",
                hook_status,
                expected="script hook and storyboard shots are present",
                observed={"hook_count": len(hooks or []), "shot_count": len(shots)},
                evidence_source="generate_script/generate_storyboard outputs",
                action="补齐 Hook 或分镜结构后人工复核。" if hook_status == "warn" else "",
            )
        )

        by_id = {item["id"]: item for item in checks}
        score_hook = _score(by_id["creative_structure"]["status"])
        score_visual = round(
            (
                _score(by_id["video_source"]["status"])
                + _score(by_id["compose_result"]["status"])
                + _score(by_id["duration"]["status"])
                + _score(by_id["visual_coverage"]["status"])
                + _score(by_id["aspect_ratio"]["status"])
            )
            / 5,
            2,
        )
        score_audio = _score(by_id["audio"]["status"])
        score_compliance = _score(by_id["compliance"]["status"])
        score_total = round(
            score_hook * 0.2
            + score_visual * 0.4
            + score_audio * 0.15
            + score_compliance * 0.25,
            2,
        )
        failures = [item for item in checks if item["status"] == "fail"]
        warnings = [item for item in checks if item["status"] == "warn"]
        passed = not failures
        report = {
            "schema_version": 1,
            "passed": passed,
            "score_total": score_total,
            "score_hook": score_hook,
            "score_visual": score_visual,
            "score_audio": score_audio,
            "score_compliance": score_compliance,
            "source": {
                "task": TaskName.COMPOSE_VIDEO.value,
                "uri": source_uri or None,
                "pipeline_version": compose.get("_source_version", ctx.version),
            },
            "checks": checks,
            "failures": failures,
            "warnings": warnings,
            "evidence_policy": "pipeline_measurements_only",
        }
        uri = await _put_json(ctx, "qa/report.json", report)
        message = (
            f"确定性质检{'通过' if passed else '未通过'} · {score_total:.0f}分 · "
            f"{len(failures)} 项失败 / {len(warnings)} 项待确认"
        )
        return AgentResult(
            success=True,
            output={"stage": TaskName.QA_CHECK.value, "message": message, **report},
            artifacts=[
                _artifact(
                    ArtifactType.QA.value,
                    uri,
                    summary=message,
                    preview=report,
                    source="quality_agent",
                )
            ],
        )


def _script_hooks(ctx: AgentContext) -> list[str]:
    compliance = _prior(ctx, TaskName.COMPLIANCE_REVIEW)
    generated = _prior(ctx, TaskName.GENERATE_SCRIPT)
    candidates = [
        compliance.get("approved_script"),
        compliance.get("script_package"),
        generated.get("script_package"),
        generated,
    ]
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        hooks = [str(item).strip() for item in candidate.get("hooks") or [] if str(item).strip()]
        if hooks:
            return list(dict.fromkeys(hooks))
    return []


class VariantManifestAgent(BaseAgent):
    """Create variant descriptors over existing media without claiming a render."""

    name = "experiment_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        compose = _prior(ctx, TaskName.COMPOSE_VIDEO)
        qa = _prior(ctx, TaskName.QA_CHECK)
        source_uri = _video_source(compose)
        if not source_uri or not _is_video_uri(source_uri):
            return AgentResult(
                success=False,
                error="variants require a completed video artifact from compose_video",
                retryable=False,
            )

        requested_count = max(1, min(5, int((ctx.input_data or {}).get("variant_count") or 1)))
        hooks = _script_hooks(ctx)
        selected_hooks: list[str | None] = hooks[:requested_count] or [None]
        variants = [
            {
                "variant_id": f"v{ctx.version}-{index}",
                "variant_index": index,
                "hook": hook,
                "source_uri": source_uri,
                "source_task": TaskName.COMPOSE_VIDEO.value,
                "source_version": compose.get("_source_version", ctx.version),
                "pipeline_version": ctx.version,
                "qa_passed": qa.get("passed"),
                "media_generated": False,
                "status": "reference_only",
            }
            for index, hook in enumerate(selected_hooks)
        ]
        warnings: list[str] = []
        if len(variants) < requested_count:
            missing_count = requested_count - len(variants)
            warnings.append(
                f"仅有 {len(hooks)} 个上游 Hook，未虚构剩余 {missing_count} 个变体。"
            )
        if qa.get("passed") is False:
            warnings.append("上游 QA 未通过；这些引用仅供复核，不应直接发布。")

        manifest = {
            "schema_version": 1,
            "requested_count": requested_count,
            "created_count": len(variants),
            "media_generated": False,
            "generation_mode": "existing_media_reference",
            "source": {
                "task": TaskName.COMPOSE_VIDEO.value,
                "uri": source_uri,
                "pipeline_version": compose.get("_source_version", ctx.version),
            },
            "variants": variants,
            "warnings": warnings,
        }
        uri = await _put_json(ctx, "variants/manifest.json", manifest)
        message = (
            f"已整理 {len(variants)} 个可追溯变体引用；未生成新媒体"
            + (f" · {len(warnings)} 项提示" if warnings else "")
        )
        return AgentResult(
            success=True,
            output={"stage": TaskName.GENERATE_VARIANTS.value, "message": message, **manifest},
            artifacts=[
                _artifact(
                    ArtifactType.VARIANT_MANIFEST.value,
                    uri,
                    summary=message,
                    preview=manifest,
                    source="variant_agent",
                )
            ],
        )
