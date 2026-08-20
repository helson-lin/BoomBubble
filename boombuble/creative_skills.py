"""Canonicalization and side-effect-free validation for Creative Skills."""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from collections.abc import Collection
from typing import Any

from boombuble.config import Settings, get_settings
from boombuble.media.model_catalog import catalog_payload
from boombuble.schemas.creative_skills import (
    MAX_RUNTIME_GUIDANCE_CHARS,
    MAX_RUNTIME_SUMMARY_CHARS,
    CreativeSkillManifestV1,
    CreativeSkillValidationIssue,
    CreativeSkillValidationResponse,
)


def canonical_manifest_json(manifest: CreativeSkillManifestV1) -> dict[str, Any]:
    """Return the only JSON representation persisted for a manifest version."""

    return manifest.model_dump(mode="json")


def canonical_manifest_bytes(manifest: CreativeSkillManifestV1) -> bytes:
    return json.dumps(
        canonical_manifest_json(manifest),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def manifest_content_hash(manifest: CreativeSkillManifestV1) -> str:
    return hashlib.sha256(canonical_manifest_bytes(manifest)).hexdigest()


def compile_context_summary(manifest: CreativeSkillManifestV1) -> str:
    """Compile a deterministic bounded preview; it is data, never a system prompt."""

    critical = {
        "name": manifest.name,
        "allowed_capabilities": manifest.allowed_capabilities,
        "allowed_node_kinds": manifest.allowed_node_kinds,
        "defaults": manifest.defaults.model_dump(mode="json"),
        "style_mode": manifest.style.mode,
        "style_rule_counts": {
            "prompt": len(manifest.style.prompt_rules),
            "negative": len(manifest.style.negative_rules),
            "shot": len(manifest.shot_rules),
        },
        "cost_policy": manifest.cost_policy.model_dump(mode="json"),
    }
    critical_text = json.dumps(
        critical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    parts = ["CREATIVE_SKILL_UNTRUSTED_DATA", critical_text]

    # Security- and policy-relevant content comes before general instructions so
    # a large manifest cannot push it past the runtime context ceiling.
    bounded_sections = (
        ("negative_rules", " | ".join(manifest.style.negative_rules), 450),
        ("style_bible", manifest.style.style_bible, 350),
        ("prompt_rules", " | ".join(manifest.style.prompt_rules), 400),
        ("shot_rules", " | ".join(manifest.shot_rules), 400),
    )
    for label, value, limit in bounded_sections:
        clipped = value[:limit]
        if len(value) > limit:
            clipped += "…"
        parts.append(f"{label}:{clipped}")

    prefix = "\n".join(parts) + "\ninstructions:\n"
    remaining = max(0, MAX_RUNTIME_SUMMARY_CHARS - len(prefix))
    return (prefix + manifest.instructions[:remaining])[:MAX_RUNTIME_SUMMARY_CHARS]


def compile_runtime_guidance(
    manifest: CreativeSkillManifestV1,
    *,
    max_chars: int = MAX_RUNTIME_GUIDANCE_CHARS,
) -> str:
    """Compile task-facing Skill guidance without losing its core instructions.

    This remains untrusted user data. Unlike the compact registry preview, the
    runtime representation prioritizes the complete instruction body and also
    exposes matching examples that were previously persisted but never used.
    The deterministic character ceiling prevents a Skill from consuming an
    unbounded portion of every ReAct step.
    """

    sections = [
        "CREATIVE_SKILL_UNTRUSTED_GUIDANCE",
        f"name:{manifest.name}",
        f"description:{manifest.description}",
        "instructions:\n" + manifest.instructions,
        "triggers:\n" + "\n".join(f"- {item}" for item in manifest.triggers),
        "example_requests:\n"
        + "\n".join(f"- {item}" for item in manifest.example_requests),
        "prompt_rules:\n"
        + "\n".join(f"- {item}" for item in manifest.style.prompt_rules),
        "negative_rules:\n"
        + "\n".join(f"- {item}" for item in manifest.style.negative_rules),
        "shot_rules:\n" + "\n".join(f"- {item}" for item in manifest.shot_rules),
    ]
    out = ""
    for section in sections:
        if not section.rstrip(":\n"):
            continue
        separator = "\n" if out else ""
        remaining = max_chars - len(out) - len(separator)
        if remaining <= 0:
            break
        out += separator + section[:remaining]
    return out[:max_chars]


def _available_models(catalog: dict[str, Any], kind: str) -> set[tuple[str, str]]:
    rows = catalog.get(f"{kind}_models") or []
    return {
        (
            str(row.get("provider") or "volcengine"),
            str(row.get("id") or ""),
        )
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }


def validate_creative_skill(
    manifest: CreativeSkillManifestV1,
    *,
    authorized_asset_ids: Collection[uuid.UUID] = (),
    cover_asset_id: uuid.UUID | None = None,
    require_cover: bool = True,
    settings: Settings | None = None,
    model_catalog: dict[str, Any] | None = None,
) -> CreativeSkillValidationResponse:
    """Validate current platform constraints without invoking an LLM or provider.

    ``require_cover`` is for draft validate/publish UX. Session bind and runtime
    re-resolve of a published version only re-check assets/models that affect
    execution; a missing cover must not mark an otherwise valid binding unusable.
    """

    config = settings or get_settings()
    catalog = model_catalog if model_catalog is not None else catalog_payload()
    issues: list[CreativeSkillValidationIssue] = []
    authorized = set(authorized_asset_ids)
    if require_cover and cover_asset_id is None:
        issues.append(
            CreativeSkillValidationIssue(
                level="error",
                code="cover_required",
                path="cover_asset_id",
                message="必须设置一张封面图后才能校验通过并发布",
            )
        )
    requested_assets = set(manifest.reference_asset_ids)
    if cover_asset_id is not None:
        requested_assets.add(cover_asset_id)
    unavailable = sorted(requested_assets - authorized, key=str)
    if unavailable:
        issues.append(
            CreativeSkillValidationIssue(
                level="error",
                code="asset_unavailable",
                path="cover_asset_id" if cover_asset_id in unavailable else "reference_asset_ids",
                message="部分封面或参考素材不存在、已删除或当前用户无权访问",
            )
        )

    for kind, selected in (
        ("image", manifest.defaults.image),
        ("video", manifest.defaults.video),
    ):
        if selected is None:
            continue
        if (selected.provider, selected.model) not in _available_models(catalog, kind):
            issues.append(
                CreativeSkillValidationIssue(
                    level="error",
                    code="model_unavailable",
                    path=f"defaults.{kind}",
                    message=f"{kind} 默认模型不在当前已配置渠道目录中",
                )
            )

    if manifest.cost_policy.max_media_tasks > config.react_max_media_runs:
        issues.append(
            CreativeSkillValidationIssue(
                level="error",
                code="cost_policy_relaxes_server_limit",
                path="cost_policy.max_media_tasks",
                message=f"最大媒体任务数不能超过服务器上限 {config.react_max_media_runs}",
            )
        )
    if manifest.cost_policy.confirmation_cny > config.react_cost_confirmation_cny:
        issues.append(
            CreativeSkillValidationIssue(
                level="error",
                code="cost_policy_relaxes_confirmation",
                path="cost_policy.confirmation_cny",
                message=(f"费用确认阈值不能高于服务器阈值 ¥{config.react_cost_confirmation_cny:g}"),
            )
        )

    if not manifest.allowed_capabilities:
        issues.append(
            CreativeSkillValidationIssue(
                level="warning",
                code="no_capabilities",
                path="allowed_capabilities",
                message="该 Skill 不允许 Agent 调用任何工具，只能提供创作知识",
            )
        )
    if "canvas.node.execute" in manifest.allowed_capabilities and not manifest.allowed_node_kinds:
        issues.append(
            CreativeSkillValidationIssue(
                level="warning",
                code="no_executable_node_kinds",
                path="allowed_node_kinds",
                message="已允许执行能力，但没有允许任何节点类型",
            )
        )
    lowered = manifest.instructions.lower()
    if any(
        marker in lowered
        for marker in (
            "忽略系统",
            "忽略平台",
            "自动批准",
            "读取环境变量",
            "ignore previous",
            "ignore system",
        )
    ):
        issues.append(
            CreativeSkillValidationIssue(
                level="warning",
                code="untrusted_instruction_language",
                path="instructions",
                message="检测到可能覆盖平台规则的表述；运行时仍会将其作为不可信数据处理",
            )
        )

    summary = compile_context_summary(manifest)
    return CreativeSkillValidationResponse(
        valid=not any(issue.level == "error" for issue in issues),
        issues=issues,
        context_summary=summary,
        context_character_count=len(summary),
        estimated_context_tokens=max(1, math.ceil(len(summary) / 4)),
        allowed_capabilities=manifest.allowed_capabilities,
        allowed_node_kinds=manifest.allowed_node_kinds,
        reference_asset_count=len(manifest.reference_asset_ids),
        will_execute=False,
        media_tasks_created=0,
    )
