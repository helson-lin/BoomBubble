"""Demo agents for MVP console — produce visible intermediate artifacts.

These are not production LLM/TTS/FFmpeg paths; they simulate each stage with
deterministic content so the dashboard can show process + products.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.schemas.enums import ArtifactType, TaskName
from boombuble.storage import get_storage


def _brief(ctx: AgentContext) -> dict[str, Any]:
    return ctx.product_brief or {}


def _product_name(ctx: AgentContext) -> str:
    return str(_brief(ctx).get("product_name") or "商品")


def _selling(ctx: AgentContext) -> list[str]:
    v = _brief(ctx).get("selling_points") or []
    return [str(x) for x in v] if isinstance(v, list) else []


def _pain(ctx: AgentContext) -> list[str]:
    v = _brief(ctx).get("pain_points") or []
    return [str(x) for x in v] if isinstance(v, list) else []


def _duration(ctx: AgentContext) -> int:
    try:
        return int(_brief(ctx).get("duration_sec") or 20)
    except (TypeError, ValueError):
        return 20


def _promo_cta(ctx: AgentContext) -> str:
    promo = _brief(ctx).get("promo") or {}
    if isinstance(promo, dict) and promo.get("cta"):
        return str(promo["cta"])
    return "点击下方链接立即购买"


def _key(ctx: AgentContext, *parts: str) -> str:
    return "/".join(["jobs", str(ctx.job_id), f"v{ctx.version}", *parts])


async def _put_json(ctx: AgentContext, rel: str, data: dict[str, Any]) -> str:
    storage = get_storage()
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return await storage.put_bytes(_key(ctx, rel), payload, content_type="application/json")


async def _put_text(
    ctx: AgentContext, rel: str, text: str, content_type: str = "text/plain"
) -> str:
    storage = get_storage()
    return await storage.put_bytes(_key(ctx, rel), text.encode("utf-8"), content_type=content_type)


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
            "source": "demo_agent",
        },
    }


class ValidateProductAgent(BaseAgent):
    name = "product_validator"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.35)
        brief = _brief(ctx)
        images = (brief.get("assets") or {}).get("images") or []
        issues: list[str] = []
        if not brief.get("product_name"):
            issues.append("缺少商品名称")
        if not brief.get("selling_points"):
            issues.append("缺少卖点")
        if len(images) < 1:
            issues.append("建议至少 1 张商品图（demo 模式可放行）")

        ok = bool(brief.get("product_name"))
        if not ok:
            return AgentResult(
                success=False, error="商品校验失败: " + "; ".join(issues), retryable=False
            )

        out = {
            "stage": "validate_product",
            "message": "商品字段校验通过（demo）",
            "product_name": _product_name(ctx),
            "image_count": len(images),
            "issues": issues,
            "duration_sec": _duration(ctx),
        }
        uri = await _put_json(ctx, "validate.json", out)
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.PRODUCT_BRIEF.value,
                    uri,
                    summary=f"校验通过 · {_product_name(ctx)} · {len(images)} 张图",
                    preview=out,
                )
            ],
        )


class ScriptAgent(BaseAgent):
    name = "script_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.45)
        name = _product_name(ctx)
        sell = _selling(ctx)
        pain = _pain(ctx)
        duration = _duration(ctx)
        cta = _promo_cta(ctx)
        sp0 = sell[0] if sell else "核心卖点"
        pain0 = pain[0] if pain else "使用困扰"

        hooks = [
            f"还在为「{pain0}」发愁吗？",
            f"{name}，{sp0}真的有感",
            f"学生党/上班族，这款{name}别乱买",
        ]
        # Rough timeline for duration
        segs = [
            {"start": 0.0, "end": 2.8, "text": hooks[0]},
            {
                "start": 2.8,
                "end": min(8.0, duration * 0.4),
                "text": f"{name}，{sp0}，解决{pain0}。",
            },
            {
                "start": min(8.0, duration * 0.4),
                "end": min(14.0, duration * 0.7),
                "text": "、".join(sell[:3]) if sell else f"{name}值得一试",
            },
            {
                "start": min(14.0, duration * 0.7),
                "end": float(duration),
                "text": cta,
            },
        ]
        package = {
            "job_id": str(ctx.job_id),
            "hooks": hooks,
            "main_script": segs,
            "cta": cta,
            "cover_titles": [f"{name}种草", sp0, f"限时了解{name}"],
            "variant_index": 0,
            "demo": True,
        }
        uri = await _put_json(ctx, "script.json", package)
        out = {
            "stage": "generate_script",
            "message": "已生成 3 个 hook + 口播脚本（demo，非 LLM）",
            "hooks": hooks,
            "script_lines": [s["text"] for s in segs],
            "cta": cta,
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.SCRIPT.value,
                    uri,
                    summary=f"脚本 · hook: {hooks[0][:24]}…",
                    preview=package,
                )
            ],
        )


class ComplianceAgent(BaseAgent):
    name = "compliance_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.3)
        banned = ["第一", "最强", "100%", "根治", "国家级"]
        # Pull previous script text from brief only; demo always low risk
        text_blob = " ".join(_selling(ctx) + _pain(ctx) + [_product_name(ctx)])
        hits = [w for w in banned if w in text_blob]
        report = {
            "risk_level": "medium" if hits else "low",
            "issues": [
                {"type": "absolute_claim", "text": w, "suggestion": f"避免使用「{w}」"}
                for w in hits
            ],
            "approved": True,
            "message": "合规审核通过（规则 demo）",
        }
        uri = await _put_json(ctx, "compliance.json", report)
        return AgentResult(
            success=True,
            output={
                "stage": "compliance_review",
                "message": report["message"],
                "risk_level": report["risk_level"],
                "issue_count": len(hits),
            },
            artifacts=[
                _artifact(
                    ArtifactType.COMPLIANCE.value,
                    uri,
                    summary=f"合规 · risk={report['risk_level']}",
                    preview=report,
                )
            ],
        )


class StoryboardAgent(BaseAgent):
    name = "storyboard_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.4)
        duration = float(_duration(ctx))
        name = _product_name(ctx)
        shots = [
            {
                "shot_id": "s1",
                "start": 0.0,
                "end": 2.8,
                "visual_type": "product_closeup",
                "asset_ref": "p1",
                "subtitle": f"还在为痛点发愁？试试{name}",
                "motion": "slow_zoom_in",
            },
            {
                "shot_id": "s2",
                "start": 2.8,
                "end": min(10.0, duration * 0.5),
                "visual_type": "usage_demo",
                "asset_ref": "p2",
                "subtitle": "、".join(_selling(ctx)[:2]) or "核心卖点展示",
                "motion": "pan_right",
            },
            {
                "shot_id": "s3",
                "start": min(10.0, duration * 0.5),
                "end": min(16.0, duration * 0.8),
                "visual_type": "evidence",
                "asset_ref": "p3",
                "subtitle": "参数/证据点速览",
                "motion": "cut",
            },
            {
                "shot_id": "s4",
                "start": min(16.0, duration * 0.8),
                "end": duration,
                "visual_type": "cta_card",
                "asset_ref": None,
                "subtitle": _promo_cta(ctx),
                "motion": "static",
            },
        ]
        timeline = {"job_id": str(ctx.job_id), "shots": shots, "variant_index": 0, "demo": True}
        uri = await _put_json(ctx, "storyboard.json", timeline)
        srt_lines = []
        for i, s in enumerate(shots, 1):
            srt_lines.append(str(i))
            srt_lines.append(f"00:00:{int(s['start']):02d},000 --> 00:00:{int(s['end']):02d},000")
            srt_lines.append(s["subtitle"])
            srt_lines.append("")
        srt_uri = await _put_text(ctx, "subtitle.srt", "\n".join(srt_lines), "application/x-subrip")
        out = {
            "stage": "generate_storyboard",
            "message": f"已拆 {len(shots)} 个镜头 + 字幕（demo）",
            "shot_count": len(shots),
            "shots": [
                {"id": s["shot_id"], "subtitle": s["subtitle"], "motion": s["motion"]}
                for s in shots
            ],
        }
        return AgentResult(
            success=True,
            output=out,
            artifacts=[
                _artifact(
                    ArtifactType.STORYBOARD.value,
                    uri,
                    summary=f"分镜 · {len(shots)} shots",
                    preview=timeline,
                ),
                _artifact(
                    ArtifactType.SUBTITLE.value,
                    srt_uri,
                    summary="字幕 SRT",
                    preview={"lines": len(shots)},
                ),
            ],
        )


class AssetAgent(BaseAgent):
    name = "asset_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.5)
        images = (_brief(ctx).get("assets") or {}).get("images") or []
        clips = []
        for i, img in enumerate(images[:5] or ["placeholder"]):
            meta = {
                "source_image": img,
                "motion": "slow_zoom_in" if i % 2 == 0 else "pan_left",
                "width": 1080,
                "height": 1920,
                "duration_sec": 3.0,
            }
            uri = await _put_json(ctx, f"clips/clip_{i + 1}.json", meta)
            clips.append({"uri": uri, "index": i})
        manifest = {"clips": clips, "message": "商品图动效参数已生成（demo，未真渲染）"}
        uri = await _put_json(ctx, "assets_manifest.json", manifest)
        return AgentResult(
            success=True,
            output={
                "stage": "process_assets",
                "message": f"处理 {len(clips)} 个镜头素材参数",
                "clip_count": len(clips),
            },
            artifacts=[
                _artifact(
                    ArtifactType.TIMELINE.value,
                    uri,
                    summary=f"素材 · {len(clips)} clips",
                    preview=manifest,
                )
            ],
        )


class VoiceAgent(BaseAgent):
    name = "voice_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.55)
        name = _product_name(ctx)
        script_text = f"还在为使用困扰发愁吗？{name}，核心卖点已就绪。{_promo_cta(ctx)}"
        # Fake audio marker file (not real TTS)
        uri = await _put_text(
            ctx,
            "voice/narration.txt",
            f"[DEMO TTS / 火山引擎占位]\nprovider=volcengine(demo)\ntext={script_text}\n",
            "text/plain",
        )
        meta_uri = await _put_json(
            ctx,
            "voice/meta.json",
            {
                "provider": "volcengine",
                "mode": "demo_placeholder",
                "text": script_text,
                "duration_sec": max(8, _duration(ctx) - 2),
                "voice_id": "demo_zh_female",
            },
        )
        return AgentResult(
            success=True,
            output={
                "stage": "synthesize_voice",
                "message": "配音占位已生成（demo，未调真实 TTS）",
                "provider": "volcengine",
                "text_preview": script_text[:80],
                "duration_sec": max(8, _duration(ctx) - 2),
            },
            artifacts=[
                _artifact(
                    ArtifactType.AUDIO.value,
                    uri,
                    summary="口播音频占位",
                    preview={"text": script_text, "meta_uri": meta_uri},
                )
            ],
        )


class RenderAgent(BaseAgent):
    name = "render_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.6)
        name = _product_name(ctx)
        duration = _duration(ctx)
        # Placeholder "video" as JSON description — real mp4 comes later with FFmpeg
        video_doc = {
            "format": "1080x1920",
            "duration_sec": duration,
            "codec": "h264+aac (pending ffmpeg)",
            "product": name,
            "note": "demo 占位，非真实 mp4",
        }
        uri = await _put_json(ctx, "render/final.placeholder.json", video_doc)
        cover = await _put_text(ctx, "render/cover.txt", f"COVER: {name}\n", "text/plain")
        return AgentResult(
            success=True,
            output={
                "stage": "compose_video",
                "message": f"成片占位已写出 · {duration}s 9:16（demo）",
                "resolution": "1080x1920",
                "duration_sec": duration,
            },
            artifacts=[
                _artifact(
                    ArtifactType.VIDEO.value,
                    uri,
                    summary=f"成片占位 · {duration}s 9:16",
                    preview=video_doc,
                ),
                _artifact(
                    ArtifactType.COVER.value,
                    cover,
                    summary=f"封面 · {name}",
                    preview={"title": name},
                ),
            ],
        )


class QAAgent(BaseAgent):
    name = "qa_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.35)
        duration = _duration(ctx)
        scores = {
            "score_total": 82.0,
            "score_hook": 80.0,
            "score_visual": 78.0,
            "score_audio": 75.0,
            "score_compliance": 90.0,
            "checks": {
                "duration_ok": 15 <= duration <= 30,
                "resolution": "1080x1920",
                "has_audio_placeholder": True,
                "has_subtitles": True,
            },
            "message": "基础质检通过（demo 规则）",
        }
        uri = await _put_json(ctx, "qa/report.json", scores)
        return AgentResult(
            success=True,
            output={
                "stage": "qa_check",
                "message": scores["message"],
                "score_total": scores["score_total"],
                "checks": scores["checks"],
            },
            artifacts=[
                _artifact(
                    ArtifactType.QA.value,
                    uri,
                    summary=f"QA 总分 {scores['score_total']}",
                    preview=scores,
                )
            ],
        )


class ExperimentAgent(BaseAgent):
    name = "experiment_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        await asyncio.sleep(0.4)
        name = _product_name(ctx)
        variants = []
        for i, hook in enumerate(
            [
                "还在为痛点发愁吗？",
                f"{name}，卖点真的有感",
                f"种草{name}，点这里",
            ]
        ):
            doc = {"variant_index": i, "hook": hook, "product": name, "demo": True}
            uri = await _put_json(ctx, f"variants/v{i}.json", doc)
            variants.append(
                _artifact(
                    ArtifactType.VIDEO.value,
                    uri,
                    summary=f"变体 v{i} · {hook[:20]}",
                    preview=doc,
                    variant_index=i,
                )
            )
        return AgentResult(
            success=True,
            output={
                "stage": "generate_variants",
                "message": f"已生成 {len(variants)} 个 hook 变体占位",
                "variant_count": len(variants),
                "hooks": [v["metadata"]["preview"]["hook"] for v in variants],
            },
            artifacts=variants,
        )


def build_demo_registry() -> dict[TaskName, BaseAgent]:
    return {
        TaskName.VALIDATE_PRODUCT: ValidateProductAgent(),
        TaskName.GENERATE_SCRIPT: ScriptAgent(),
        TaskName.COMPLIANCE_REVIEW: ComplianceAgent(),
        TaskName.GENERATE_STORYBOARD: StoryboardAgent(),
        TaskName.PROCESS_ASSETS: AssetAgent(),
        TaskName.SYNTHESIZE_VOICE: VoiceAgent(),
        TaskName.COMPOSE_VIDEO: RenderAgent(),
        TaskName.QA_CHECK: QAAgent(),
        TaskName.GENERATE_VARIANTS: ExperimentAgent(),
    }
