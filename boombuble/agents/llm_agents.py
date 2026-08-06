"""LLM-backed agents: script / compliance / storyboard."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _put_json, _put_text
from boombuble.llm.service import chat_structured
from boombuble.prompts.templates import (
    BREAKDOWN_SYSTEM,
    BREAKDOWN_USER,
    COMPLIANCE_SYSTEM,
    COMPLIANCE_USER,
    SCRIPT_SYSTEM,
    SCRIPT_USER,
    STORYBOARD_SYSTEM,
    STORYBOARD_USER,
)
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.llm.service import is_transient_llm_error
from boombuble.schemas.enums import ArtifactType, TaskName
from boombuble.schemas.script import ScriptPackage, ScriptSegment
from boombuble.schemas.storyboard import StoryboardShot, StoryboardTimeline
from boombuble.templates import (
    instantiate_storyboard_shots,
    resolve_template,
    script_prompt_block,
    storyboard_recipe_block,
)
from boombuble.voice_budget import compute_voice_budget, fit_script_package

log = get_logger(__name__)

# Lightweight local compliance — used when LLM gateway times out (HTTP 524 etc.)
_ABS_CLAIM_PATTERNS = (
    "最强",
    "第一",
    "第一名",
    "100%",
    "百分之百",
    "根治",
    "永久",
    "绝对",
    "国家级",
    "世界级",
    "包治",
    "无效退款",
)


def _script_plain_text(script: dict[str, Any]) -> str:
    parts: list[str] = []
    for h in script.get("hooks") or []:
        parts.append(str(h))
    for item in script.get("main_script") or []:
        if isinstance(item, dict):
            parts.append(str(item.get("text") or ""))
        else:
            parts.append(str(item))
    if script.get("cta"):
        parts.append(str(script["cta"]))
    return "\n".join(parts)


def _local_compliance_scan(script: dict[str, Any]) -> tuple[str, list[dict[str, str]], bool]:
    """Rule-based fallback: flag absolute claims; never hard-block pipeline."""
    text = _script_plain_text(script)
    issues: list[dict[str, str]] = []
    for pat in _ABS_CLAIM_PATTERNS:
        if pat in text:
            issues.append(
                {
                    "type": "absolute_claim",
                    "text": pat,
                    "suggestion": f"避免绝对化表述「{pat}」，改为可验证描述",
                }
            )
    if issues:
        return "medium", issues, True
    return "low", [], True


def _slim_product_for_compliance(brief: dict[str, Any]) -> dict[str, Any]:
    """Drop heavy fields (long image URLs) to reduce gateway timeout risk."""
    assets = brief.get("assets") or {}
    images = assets.get("images") or []
    return {
        "product_name": brief.get("product_name"),
        "category": brief.get("category"),
        "selling_points": (brief.get("selling_points") or [])[:5],
        "pain_points": (brief.get("pain_points") or [])[:5],
        "promo": brief.get("promo") or {},
        "image_count": len(images) if isinstance(images, list) else 0,
        "platform": brief.get("platform"),
        "duration_sec": brief.get("duration_sec"),
    }


class _ScriptLLMOut(BaseModel):
    hooks: list[str] = Field(min_length=1, max_length=5)
    main_script: list[ScriptSegment] = Field(min_length=1)
    cta: str = ""
    cover_titles: list[str] = Field(default_factory=list)


class _ComplianceIssue(BaseModel):
    type: str = "unknown"
    text: str = ""
    suggestion: str = ""


class _ComplianceLLMOut(BaseModel):
    risk_level: str = "low"
    issues: list[_ComplianceIssue] = Field(default_factory=list)
    approved: bool = True
    approved_script: _ScriptLLMOut | None = None
    summary: str = ""


class _StoryboardLLMOut(BaseModel):
    shots: list[StoryboardShot] = Field(min_length=1)


def _artifact(
    artifact_type: str,
    uri: str,
    *,
    summary: str = "",
    preview: dict[str, Any] | None = None,
    variant_index: int = 0,
) -> dict[str, Any]:
    return {
        "artifact_type": artifact_type,
        "uri": uri,
        "variant_index": variant_index,
        "metadata": {
            "summary": summary,
            "preview": preview or {},
            "source": "llm_agent",
        },
    }


def _brief_json(ctx: AgentContext) -> str:
    return json.dumps(ctx.product_brief or {}, ensure_ascii=False, indent=2)


def _script_from_ctx(ctx: AgentContext) -> dict[str, Any] | None:
    """Resolve script package from prior task outputs."""
    data = ctx.input_data or {}
    for key in ("script_package", "approved_script", "script"):
        if isinstance(data.get(key), dict) and data[key].get("main_script"):
            return data[key]
    # nested under task outputs
    prior = data.get("prior_outputs") or {}
    for tname in ("compliance_review", "generate_script"):
        out = prior.get(tname) or {}
        if isinstance(out.get("script_package"), dict):
            return out["script_package"]
        if isinstance(out.get("approved_script"), dict):
            return out["approved_script"]
    # drama path: synthesize a script from the scene breakdown beats
    bd = prior.get(TaskName.BREAKDOWN_SCRIPT.value) or {}
    scenes = (bd.get("breakdown") or {}).get("scenes") or bd.get("scenes") or []
    if scenes:
        segments = [
            {"start": 0, "end": 1, "text": str(beat.get("dialogue") or "")}
            for scene in scenes
            for beat in (scene.get("beats") or [])
            if beat.get("dialogue")
        ]
        if segments:
            return {"main_script": segments}
    return None


class LLMScriptAgent(BaseAgent):
    name = "script_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        settings = get_settings()
        brief = ctx.product_brief or {}
        platform = str(brief.get("platform") or "douyin")
        style = str(brief.get("style") or "ugc")
        duration = int(brief.get("duration_sec") or settings.default_duration_sec)
        budget = compute_voice_budget(
            duration, chars_per_sec=settings.tts_chars_per_sec
        )
        tmpl = resolve_template(brief)
        style_label = f"{tmpl.get('template_id')} / {tmpl.get('label')}"

        user = SCRIPT_USER.format(
            platform=platform,
            duration_sec=budget.duration_sec,
            style=style_label or style,
            template_block=script_prompt_block(tmpl),
            voice_budget=budget.as_prompt_block(),
            product_json=_brief_json(ctx),
        )
        try:
            parsed, meta = await chat_structured(
                system=SCRIPT_SYSTEM,
                user=user,
                schema=_ScriptLLMOut,
            )
        except Exception as exc:  # noqa: BLE001
            return AgentResult(success=False, error=f"script LLM failed: {exc}", retryable=True)

        # Ensure hook list includes template hook line
        hooks = list(parsed.hooks or [])
        if tmpl.get("hook_line") and tmpl["hook_line"] not in hooks:
            hooks = [tmpl["hook_line"], *hooks][:5]

        package = ScriptPackage(
            job_id=str(ctx.job_id),
            hooks=hooks,
            main_script=parsed.main_script,
            cta=parsed.cta,
            cover_titles=parsed.cover_titles or [],
            variant_index=0,
        )
        raw_dict = package.model_dump(mode="json")
        package_dict, budget, fit_stats = fit_script_package(
            raw_dict,
            budget.duration_sec,
            chars_per_sec=settings.tts_chars_per_sec,
        )
        package_dict["job_id"] = str(ctx.job_id)
        package_dict["voice_budget"] = budget.to_dict()
        package_dict["fit_stats"] = fit_stats
        package_dict["template_id"] = tmpl.get("template_id")
        package_dict["hook_type"] = tmpl.get("hook_type")
        uri = await _put_json(ctx, "script.json", package_dict)

        lines = [s.get("text", "") for s in package_dict.get("main_script") or []]
        out = {
            "stage": "generate_script",
            "message": (
                f"LLM 脚本 · {tmpl.get('label')} · {fit_stats['fitted_chars']}字/"
                f"{budget.duration_sec}s · 上限{budget.max_chars}字"
                f"{' · 已裁剪' if fit_stats.get('trimmed') else ''}"
            ),
            "hooks": package_dict.get("hooks") or [],
            "script_lines": lines,
            "cta": package_dict.get("cta"),
            "script_package": package_dict,
            "template_id": tmpl.get("template_id"),
            "hook_type": tmpl.get("hook_type"),
            "voice_budget": budget.to_dict(),
            "fit_stats": fit_stats,
            "llm": {
                "provider": meta.get("provider"),
                "model": meta.get("model"),
                "usage": meta.get("usage"),
            },
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.SCRIPT.value,
                    uri,
                    summary=out["message"],
                    preview={
                        "hooks": package_dict.get("hooks"),
                        "lines": lines,
                        "template_id": tmpl.get("template_id"),
                        "hook_type": tmpl.get("hook_type"),
                        "fit_stats": fit_stats,
                        "voice_budget": budget.to_dict(),
                    },
                )
            ],
        )


class LLMComplianceAgent(BaseAgent):
    name = "compliance_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        script = _script_from_ctx(ctx)
        if not script:
            return AgentResult(
                success=False,
                error="compliance missing script_package from prior step",
                retryable=True,
            )

        settings = get_settings()
        brief = ctx.product_brief or {}
        platform = str(brief.get("platform") or "douyin")
        duration = int(brief.get("duration_sec") or settings.default_duration_sec)
        budget = compute_voice_budget(
            duration, chars_per_sec=settings.tts_chars_per_sec
        )
        # Compact payload: full product + image URLs inflate tokens and gateway latency
        product_slim = _slim_product_for_compliance(brief)
        # Compact script (no indent) for lower latency
        script_compact = {
            "hooks": script.get("hooks") or [],
            "main_script": [
                {"start": s.get("start"), "end": s.get("end"), "text": s.get("text")}
                if isinstance(s, dict)
                else s
                for s in (script.get("main_script") or [])
            ],
            "cta": script.get("cta") or "",
            "cover_titles": (script.get("cover_titles") or [])[:3],
        }
        user = COMPLIANCE_USER.format(
            platform=platform,
            product_json=json.dumps(product_slim, ensure_ascii=False),
            voice_budget=budget.as_prompt_block(),
            script_json=json.dumps(script_compact, ensure_ascii=False),
        )

        parsed: _ComplianceLLMOut | None = None
        meta: dict[str, Any] = {}
        degraded = False
        degrade_reason = ""

        try:
            parsed, meta = await chat_structured(
                system=COMPLIANCE_SYSTEM,
                user=user,
                schema=_ComplianceLLMOut,
                temperature=0.2,
            )
        except Exception as exc:  # noqa: BLE001
            # HTTP 524 / gateway timeout: soft-pass with local rules so pipeline continues
            if is_transient_llm_error(exc):
                log.warning(
                    "compliance_llm_degraded",
                    error=str(exc)[:300],
                    job_id=str(ctx.job_id),
                )
                risk, issues, approved = _local_compliance_scan(script)
                degraded = True
                degrade_reason = str(exc)[:240]
                parsed = _ComplianceLLMOut(
                    risk_level=risk,
                    issues=[_ComplianceIssue(**i) for i in issues],
                    approved=approved,
                    approved_script=None,
                    summary=(
                        f"LLM 暂不可用（{degrade_reason[:80]}），"
                        f"已用本地规则审核 · risk={risk}"
                    ),
                )
                meta = {
                    "provider": "local_fallback",
                    "model": "rule_scan",
                    "usage": {},
                    "degraded": True,
                    "error": degrade_reason,
                }
            else:
                return AgentResult(
                    success=False,
                    error=f"compliance LLM failed: {exc}",
                    retryable=True,
                )

        assert parsed is not None
        risk = (parsed.risk_level or "low").lower()
        if risk == "high" and not parsed.approved and not degraded:
            return AgentResult(
                success=False,
                error=f"compliance rejected: {parsed.summary or risk}",
                retryable=False,
                output={
                    "stage": "compliance_review",
                    "risk_level": risk,
                    "issues": [i.model_dump() for i in parsed.issues],
                },
            )

        # Prefer approved_script when present
        if parsed.approved_script:
            package = ScriptPackage(
                job_id=str(ctx.job_id),
                hooks=parsed.approved_script.hooks,
                main_script=parsed.approved_script.main_script,
                cta=parsed.approved_script.cta,
                cover_titles=parsed.approved_script.cover_titles or [],
                variant_index=0,
            )
            raw_dict = package.model_dump(mode="json")
        else:
            raw_dict = {**script, "job_id": str(ctx.job_id)}

        package_dict, budget, fit_stats = fit_script_package(
            raw_dict,
            duration,
            chars_per_sec=settings.tts_chars_per_sec,
        )
        package_dict["job_id"] = str(ctx.job_id)
        package_dict["voice_budget"] = budget.to_dict()
        package_dict["fit_stats"] = fit_stats

        report = {
            "risk_level": risk,
            "issues": [i.model_dump() for i in parsed.issues],
            "approved": True if degraded else (parsed.approved if risk != "high" else True),
            "summary": parsed.summary or f"risk={risk}",
            "approved_script": package_dict,
            "voice_budget": budget.to_dict(),
            "fit_stats": fit_stats,
            "degraded": degraded,
            "degrade_reason": degrade_reason or None,
            "llm": {
                "provider": meta.get("provider"),
                "model": meta.get("model"),
                "usage": meta.get("usage"),
            },
        }
        uri = await _put_json(ctx, "compliance.json", report)
        script_uri = await _put_json(ctx, "script_approved.json", package_dict)

        mode = "本地降级" if degraded else "LLM"
        out = {
            "stage": "compliance_review",
            "message": (
                f"{mode} 合规 · risk={risk} · {fit_stats['fitted_chars']}字/"
                f"{budget.duration_sec}s · issues={len(parsed.issues)}"
            ),
            "risk_level": risk,
            "issue_count": len(parsed.issues),
            "script_package": package_dict,
            "approved_script": package_dict,
            "voice_budget": budget.to_dict(),
            "fit_stats": fit_stats,
            "degraded": degraded,
            "llm": report["llm"],
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.COMPLIANCE.value,
                    uri,
                    summary=out["message"],
                    preview=report,
                ),
                _artifact(
                    ArtifactType.SCRIPT.value,
                    script_uri,
                    summary="合规后脚本",
                    preview=package_dict,
                ),
            ],
        )


def _merge_storyboard_with_skeleton(
    skeleton: list[dict[str, Any]],
    llm_shots: list[StoryboardShot] | list[dict[str, Any]],
    image_labels: list[str],
) -> list[dict[str, Any]]:
    """Keep template structure; take subtitle/asset_ref from LLM when compatible."""
    by_id: dict[str, Any] = {}
    for s in llm_shots:
        if isinstance(s, StoryboardShot):
            d = s.model_dump(mode="json")
        elif isinstance(s, dict):
            d = s
        else:
            continue
        sid = str(d.get("shot_id") or "")
        if sid:
            by_id[sid] = d

    merged: list[dict[str, Any]] = []
    for i, base in enumerate(skeleton):
        sid = str(base.get("shot_id") or f"s{i + 1}")
        llm = by_id.get(sid) or (llm_shots[i] if i < len(llm_shots) else None)
        if isinstance(llm, StoryboardShot):
            llm = llm.model_dump(mode="json")
        out = dict(base)
        if isinstance(llm, dict):
            sub = str(llm.get("subtitle") or "").strip()
            if sub:
                out["subtitle"] = sub
            ref = llm.get("asset_ref")
            if ref and str(ref) in image_labels:
                out["asset_ref"] = str(ref)
        if not out.get("asset_ref"):
            out["asset_ref"] = image_labels[i % len(image_labels)]
        merged.append(out)
    return merged


class LLMStoryboardAgent(BaseAgent):
    name = "storyboard_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        script = _script_from_ctx(ctx)
        if not script:
            return AgentResult(
                success=False,
                error="storyboard missing script_package from prior step",
                retryable=True,
            )

        brief = ctx.product_brief or {}
        platform = str(brief.get("platform") or "douyin")
        duration = int(brief.get("duration_sec") or 20)
        images = (brief.get("assets") or {}).get("images") or []
        image_labels = [f"p{i + 1}" for i in range(len(images))] or ["p1"]
        tmpl = resolve_template(brief)
        skeleton = instantiate_storyboard_shots(
            tmpl,
            duration_sec=float(duration),
            script=script,
            image_labels=image_labels,
        )
        recipe_block = storyboard_recipe_block(tmpl, float(duration))

        user = STORYBOARD_USER.format(
            platform=platform,
            duration_sec=duration,
            images=json.dumps(image_labels, ensure_ascii=False),
            recipe_block=recipe_block,
            script_json=json.dumps(script, ensure_ascii=False, indent=2),
        )

        meta: dict[str, Any] = {"provider": "template", "model": "skeleton"}
        llm_shots: list[Any] = []
        degraded = False
        try:
            parsed, meta = await chat_structured(
                system=STORYBOARD_SYSTEM,
                user=user,
                schema=_StoryboardLLMOut,
            )
            llm_shots = list(parsed.shots)
        except Exception as exc:  # noqa: BLE001
            # Template skeleton is enough to continue pipeline
            log.warning(
                "storyboard_llm_degraded",
                error=str(exc)[:300],
                job_id=str(ctx.job_id),
                template_id=tmpl.get("template_id"),
            )
            degraded = True
            meta = {
                "provider": "template_fallback",
                "model": "skeleton",
                "error": str(exc)[:240],
            }

        if llm_shots and not degraded:
            merged = _merge_storyboard_with_skeleton(skeleton, llm_shots, image_labels)
        else:
            merged = skeleton

        shot_models: list[StoryboardShot] = []
        for s in merged:
            try:
                shot_models.append(StoryboardShot.model_validate(s))
            except Exception:  # noqa: BLE001
                # Drop unknown extras if validation is strict on nested issues
                shot_models.append(
                    StoryboardShot(
                        shot_id=str(s.get("shot_id") or "s1"),
                        start=float(s.get("start") or 0),
                        end=float(s.get("end") or 1),
                        visual_type=str(s.get("visual_type") or "product_closeup"),
                        asset_ref=s.get("asset_ref"),
                        subtitle=str(s.get("subtitle") or ""),
                        motion=str(s.get("motion") or "slow_zoom_in"),
                        role=s.get("role"),
                        fidelity=s.get("fidelity"),
                        camera=s.get("camera"),
                        i2v_hint=s.get("i2v_hint"),
                        shot_template_id=s.get("shot_template_id"),
                        template_id=s.get("template_id"),
                    )
                )

        timeline = StoryboardTimeline(
            job_id=str(ctx.job_id),
            shots=shot_models,
            variant_index=0,
            template_id=str(tmpl.get("template_id") or ""),
            hook_type=str(tmpl.get("hook_type") or ""),
        )
        timeline_dict = timeline.model_dump(mode="json")
        uri = await _put_json(ctx, "storyboard.json", timeline_dict)

        # SRT from shots
        srt_lines: list[str] = []
        for i, s in enumerate(timeline.shots, 1):
            def ts(sec: float) -> str:
                sec = max(0.0, float(sec))
                m = int(sec // 60)
                s_int = int(sec % 60)
                ms = int(round((sec - int(sec)) * 1000))
                return f"00:{m:02d}:{s_int:02d},{ms:03d}"

            srt_lines.append(str(i))
            srt_lines.append(f"{ts(s.start)} --> {ts(s.end)}")
            srt_lines.append(s.subtitle or "")
            srt_lines.append("")
        srt_uri = await _put_text(ctx, "subtitle.srt", "\n".join(srt_lines), "application/x-subrip")

        mode = "模板骨架" if degraded else "模板+LLM"
        out = {
            "stage": "generate_storyboard",
            "message": (
                f"{mode} 分镜 · {tmpl.get('label')} · "
                f"{len(timeline.shots)} shots · model={meta.get('model')}"
            ),
            "shot_count": len(timeline.shots),
            "template_id": tmpl.get("template_id"),
            "hook_type": tmpl.get("hook_type"),
            "shots": [
                {
                    "id": s.shot_id,
                    "subtitle": s.subtitle,
                    "motion": s.motion,
                    "visual_type": s.visual_type,
                    "role": s.role,
                    "fidelity": s.fidelity,
                    "camera": s.camera,
                }
                for s in timeline.shots
            ],
            "storyboard": timeline_dict,
            "script_package": script,
            "degraded": degraded,
            "llm": {
                "provider": meta.get("provider"),
                "model": meta.get("model"),
                "usage": meta.get("usage"),
            },
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.STORYBOARD.value,
                    uri,
                    summary=(
                        f"分镜 · {tmpl.get('template_id')} · "
                        f"{len(timeline.shots)} shots"
                    ),
                    preview=timeline_dict,
                ),
                _artifact(
                    ArtifactType.SUBTITLE.value,
                    srt_uri,
                    summary="字幕 SRT",
                    preview={"lines": len(timeline.shots)},
                ),
            ],
        )


def _drama_script_text(ctx: AgentContext) -> str:
    """Collect the raw script from the conversation (agent messages) or a prior
    script stage, so drama plans can break down what the user actually wrote."""

    data = ctx.input_data or {}
    parts: list[str] = []
    for key in ("agent_messages", "agent_message"):
        val = data.get(key)
        if isinstance(val, list):
            parts.extend(str(m) for m in val if isinstance(m, str) and m.strip())
        elif isinstance(val, str) and val.strip():
            parts.append(val)
    prior = data.get("prior_outputs") or {}
    for tname in ("generate_script", "compliance_review"):
        out = prior.get(tname) or {}
        pkg = out.get("script_package") or out.get("approved_script")
        if isinstance(pkg, dict):
            for seg in pkg.get("main_script") or []:
                if isinstance(seg, dict) and seg.get("text"):
                    parts.append(str(seg["text"]))
    seen: set[str] = set()
    deduped = [p for p in parts if not (p in seen or seen.add(p))]
    return "\n\n".join(deduped).strip()


def _rule_breakdown(text: str, *, duration: int = 60) -> dict[str, Any]:
    """Deterministic fallback when the LLM gateway is unavailable: split the
    script on paragraph / sentence boundaries into up to 8 scenes."""

    chunks = [c.strip() for c in re.split(r"\n\s*\n|[。！？!?]", text) if c.strip()]
    n = max(1, min(len(chunks), 8))
    chunk_size = max(1, len(chunks) // n)
    per = round(duration / n, 1)
    scenes: list[dict[str, Any]] = []
    for i in range(n):
        seg = chunks[i * chunk_size : (i + 1) * chunk_size]
        joined = "".join(seg)
        scenes.append(
            {
                "scene_id": f"s{i + 1}",
                "title": f"场景 {i + 1}",
                "location": "",
                "time": "",
                "summary": joined[:80],
                "beats": [
                    {
                        "role": "narrator",
                        "action": "",
                        "dialogue": joined[:200],
                        "duration_sec": per,
                    }
                ],
            }
        )
    return {
        "title": "",
        "logline": text[:80],
        "characters": [],
        "scenes": scenes,
    }


class _Character(BaseModel):
    id: str
    name: str
    trait: str = ""


class _Beat(BaseModel):
    role: str
    action: str = ""
    dialogue: str = ""
    duration_sec: float = Field(default=3.0, ge=0.5, le=60)


class _Scene(BaseModel):
    scene_id: str
    title: str = ""
    location: str = ""
    time: str = ""
    summary: str = ""
    beats: list[_Beat] = Field(default_factory=list, min_length=1)


class _BreakdownLLMOut(BaseModel):
    title: str = ""
    logline: str = ""
    characters: list[_Character] = Field(default_factory=list)
    scenes: list[_Scene] = Field(default_factory=list, min_length=1)
    # Drama props / elements the video needs (locations, objects, costumes…)
    props: list[str] = Field(default_factory=list)


class LLMBreakdownAgent(BaseAgent):
    """Drama/series script breakdown: raw script → scenes / beats / characters."""

    name = "breakdown_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        script_text = _drama_script_text(ctx)
        if not script_text:
            return AgentResult(
                success=False,
                error="breakdown missing script text from agent message",
                retryable=False,
            )
        duration = int((ctx.product_brief or {}).get("duration_sec") or 60)
        user = BREAKDOWN_USER.format(
            duration_sec=duration,
            script_text=script_text[:6000],
        )
        meta: dict[str, Any] = {"provider": "llm", "model": "llm"}
        degraded = False
        try:
            parsed, meta = await chat_structured(
                system=BREAKDOWN_SYSTEM,
                user=user,
                schema=_BreakdownLLMOut,
            )
            breakdown = parsed.model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "breakdown_llm_degraded",
                error=str(exc)[:240],
                job_id=str(ctx.job_id),
            )
            breakdown = _rule_breakdown(script_text, duration=duration)
            degraded = True
            meta = {
                "provider": "rule_fallback",
                "model": "rules",
                "error": str(exc)[:200],
            }

        scene_count = len(breakdown.get("scenes") or [])
        uri = await _put_json(ctx, "breakdown.json", breakdown)
        # Sub-node orchestration: one node per scene + one prop breakdown node,
        # inserted between 剧本拆解 and 分镜 by the worker after success.
        scene_nodes: list[dict[str, Any]] = []
        for i, scene in enumerate(breakdown.get("scenes") or [], 1):
            beats = scene.get("beats") or []
            scene_nodes.append(
                {
                    "node_id": f"scene_breakdown.s{i}",
                    "title": scene.get("title") or f"场景 {i}",
                    "summary": scene.get("summary") or "",
                    "duration_sec": round(
                        sum(float(b.get("duration_sec") or 0) for b in beats), 1
                    ),
                }
            )
        props = [
            str(p).strip()
            for p in (breakdown.get("props") or [])
            if isinstance(p, str) and p.strip()
        ]
        out = {
            "stage": "breakdown_script",
            "message": (
                f"{'规则降级' if degraded else 'LLM'} 拆解 · {scene_count} 场景"
                + (f" · {len(props)} 道具" if props else "")
            ),
            "scene_count": scene_count,
            "scene_nodes": scene_nodes,
            "props": props,
            "breakdown": breakdown,
            "script_text": script_text,
            "degraded": degraded,
            "llm": {
                "provider": meta.get("provider"),
                "model": meta.get("model"),
            },
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.BREAKDOWN.value,
                    uri,
                    summary=f"剧本拆解 · {scene_count} 场景",
                    preview=breakdown,
                ),
            ],
        )


def build_llm_text_registry() -> dict[str, BaseAgent]:
    return {
        "generate_script": LLMScriptAgent(),
        "compliance_review": LLMComplianceAgent(),
        "generate_storyboard": LLMStoryboardAgent(),
        "breakdown_script": LLMBreakdownAgent(),
    }
