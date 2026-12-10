"""Creative Skill runtime policy for ReAct: context, intersection and defaults.

Skill content is untrusted user data. It can only narrow platform behavior and
never expands registered tools, authorization or cost ceilings.
"""

from __future__ import annotations

import uuid
from typing import Any

from boombuble.agents.capabilities import (
    CAPABILITIES,
    CAPABILITY_BY_ID,
    CAPABILITY_BY_TOOL,
    tool_allowed_in_mode,
)
from boombuble.creative_skills import compile_context_summary, compile_runtime_guidance
from boombuble.media.model_catalog import catalog_payload
from boombuble.orchestrator.canvas_ports import EXECUTABLE_NODE_KINDS
from boombuble.schemas.creative_skills import (
    MAX_RUNTIME_SUMMARY_CHARS,
    CreativeSkillManifestV1,
)

# Nodes the Agent may create that are not in the executable free-node set are
# still platform kinds. Skills only restrict executable media/text nodes via
# allowed_node_kinds; non-executable structure kinds stay available when the
# create capability is allowed.
_STRUCTURAL_NODE_KINDS = frozenset(
    {
        "text",
        "subtitle",
        "bgm",
        "timeline",
        "remove_background",
        "outpaint",
        "upscale",
        "inpaint",
    }
)


def parse_skill_manifest(snapshot: dict[str, Any] | None) -> CreativeSkillManifestV1 | None:
    if not isinstance(snapshot, dict) or not snapshot:
        return None
    raw = snapshot.get("manifest")
    if not isinstance(raw, dict):
        return None
    try:
        return CreativeSkillManifestV1.model_validate(raw)
    except Exception:  # noqa: BLE001
        return None


def build_active_skill_context(
    snapshot: dict[str, Any] | None,
    *,
    max_chars: int = MAX_RUNTIME_SUMMARY_CHARS,
) -> dict[str, Any] | None:
    """Build the structured active_skill payload injected into ReAct user data.

    The payload is intentionally labeled as untrusted data. Instructions are
    length-bounded deterministically and never elevated to system prompts.
    """

    if not isinstance(snapshot, dict) or not snapshot:
        return None
    manifest = parse_skill_manifest(snapshot)
    if manifest is None:
        return None
    summary = compile_context_summary(manifest)
    if len(summary) > max_chars:
        summary = summary[:max_chars]
    references = [
        str(item)
        for item in (manifest.reference_asset_ids or [])
        if item is not None
    ][:12]
    return {
        "trust": "untrusted_user_data",
        "id": str(snapshot.get("skill_id") or ""),
        "version": int(snapshot.get("version") or 0) or None,
        "name": manifest.name,
        "content_hash": str(snapshot.get("content_hash") or "") or None,
        "instructions_summary": summary,
        "instructions_character_count": len(summary),
        "runtime_guidance": compile_runtime_guidance(manifest),
        "triggers": list(manifest.triggers),
        "example_requests": list(manifest.example_requests),
        "allowed_capabilities": list(manifest.allowed_capabilities),
        "allowed_node_kinds": list(manifest.allowed_node_kinds),
        "defaults": manifest.defaults.model_dump(mode="json"),
        "style": {
            "mode": manifest.style.mode,
            "style_bible": (manifest.style.style_bible or "")[:350],
            "prompt_rule_count": len(manifest.style.prompt_rules),
            "negative_rule_count": len(manifest.style.negative_rules),
        },
        "references": references,
        "cost_policy": manifest.cost_policy.model_dump(mode="json"),
    }


def platform_tool_names() -> frozenset[str]:
    return frozenset(capability.tool_name for capability in CAPABILITIES)


def intersect_allowed_tools(
    *,
    execution_mode: str,
    skill_manifest: CreativeSkillManifestV1 | None,
) -> frozenset[str]:
    """Platform registry ∩ execution mode ∩ Skill allowed_capabilities."""

    platform = platform_tool_names()
    mode_allowed = {
        name for name in platform if tool_allowed_in_mode(name, execution_mode)
    }
    if skill_manifest is None:
        return frozenset(mode_allowed)
    if not skill_manifest.allowed_capabilities:
        # Knowledge-only Skill: no tools.
        return frozenset()
    skill_tools: set[str] = set()
    for capability_id in skill_manifest.allowed_capabilities:
        capability = CAPABILITY_BY_ID.get(capability_id)
        if capability is not None and capability.tool_name in mode_allowed:
            skill_tools.add(capability.tool_name)
    # Batch patch is a single-revision compose of create/update/connect. Adding
    # it when those capabilities are already allowed does not expand power.
    patch_parts = {"canvas_add_node", "canvas_update_node", "canvas_connect"}
    if (
        "canvas_patch" in mode_allowed
        and "canvas_patch" not in skill_tools
        and patch_parts <= skill_tools
    ):
        skill_tools.add("canvas_patch")
    return frozenset(skill_tools)


def intersect_allowed_node_kinds(
    skill_manifest: CreativeSkillManifestV1 | None,
) -> frozenset[str] | None:
    """Return None when no Skill restriction applies; otherwise the allowed set.

    When a Skill lists allowed_node_kinds, only those kinds may be created or
    executed via Agent tools. Structural kinds that appear in the list are kept;
    kinds outside EXECUTABLE_NODE_KINDS cannot be expanded by a Skill.
    """

    if skill_manifest is None:
        return None
    if not skill_manifest.allowed_node_kinds:
        # Empty list with execute capability is a soft warning at validation
        # time; at runtime it means no executable kinds.
        if "canvas.node.execute" in skill_manifest.allowed_capabilities:
            return frozenset()
        return None
    allowed = {
        kind
        for kind in skill_manifest.allowed_node_kinds
        if kind in EXECUTABLE_NODE_KINDS or kind in _STRUCTURAL_NODE_KINDS
    }
    return frozenset(allowed)


def effective_cost_limits(
    *,
    server_max_media_runs: int,
    server_confirmation_cny: float,
    skill_manifest: CreativeSkillManifestV1 | None,
) -> tuple[int, float]:
    """Skill cost_policy may only tighten server ceilings."""

    max_media = max(1, int(server_max_media_runs))
    confirmation = max(0.0, float(server_confirmation_cny))
    if skill_manifest is None:
        return max_media, confirmation
    policy = skill_manifest.cost_policy
    return (
        min(max_media, max(1, int(policy.max_media_tasks))),
        min(confirmation, max(0.0, float(policy.confirmation_cny))),
    )


def compile_skill_style_lock(skill_manifest: CreativeSkillManifestV1 | None) -> str | None:
    """Only locked-mode Skills may compile an auditable style lock."""

    if skill_manifest is None or skill_manifest.style.mode != "locked":
        return None
    bible = str(skill_manifest.style.style_bible or "").strip()
    return bible[:1000] if bible else None


def apply_skill_defaults(
    node: dict[str, Any],
    skill_manifest: CreativeSkillManifestV1 | None,
    *,
    model_catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fill missing node fields from Skill defaults; never override explicit values.

    Invalid Skill default provider/model pairs are ignored here; callers that
    need hard rejection should use :func:`reject_invalid_model_pair`.
    """

    if skill_manifest is None:
        return dict(node)
    out = dict(node)
    kind = str(out.get("kind") or "")
    defaults = skill_manifest.defaults
    catalog = model_catalog

    if kind == "gen_image" and defaults.image is not None:
        if not out.get("model") and not out.get("model_provider"):
            if _model_pair_available(
                "image", defaults.image.provider, defaults.image.model, catalog
            ):
                out["model"] = defaults.image.model
                out["model_provider"] = defaults.image.provider
                out["modelProvider"] = defaults.image.provider
        if not out.get("aspect_ratio") and not out.get("aspectRatio") and defaults.aspect_ratio:
            out["aspect_ratio"] = defaults.aspect_ratio
            out["aspectRatio"] = defaults.aspect_ratio
    if kind == "gen_video" and defaults.video is not None:
        if not out.get("model") and not out.get("model_provider"):
            if _model_pair_available(
                "video", defaults.video.provider, defaults.video.model, catalog
            ):
                out["model"] = defaults.video.model
                out["model_provider"] = defaults.video.provider
                out["modelProvider"] = defaults.video.provider
        if (
            not out.get("video_resolution")
            and not out.get("videoResolution")
            and defaults.video_resolution
        ):
            out["video_resolution"] = defaults.video_resolution
            out["videoResolution"] = defaults.video_resolution
        if out.get("duration_sec") is None and out.get("durationSec") is None:
            if defaults.duration_sec is not None:
                out["duration_sec"] = defaults.duration_sec
                out["durationSec"] = defaults.duration_sec
        if not out.get("aspect_ratio") and not out.get("aspectRatio") and defaults.aspect_ratio:
            out["aspect_ratio"] = defaults.aspect_ratio
            out["aspectRatio"] = defaults.aspect_ratio
    return out


def reject_invalid_model_pair(
    node: dict[str, Any],
    *,
    model_catalog: dict[str, Any] | None = None,
) -> str | None:
    """Return a rejection message when provider+model is explicitly invalid."""

    kind = str(node.get("kind") or "")
    if kind not in {"gen_image", "gen_video"}:
        return None
    provider = str(
        node.get("model_provider") or node.get("modelProvider") or node.get("provider") or ""
    ).strip()
    model = str(node.get("model") or "").strip()
    if not provider and not model:
        return None
    if not provider or not model:
        return "模型默认值必须同时包含 provider 与 model，不能只提供其中一个"
    catalog_kind = "image" if kind == "gen_image" else "video"
    if not _model_pair_available(catalog_kind, provider, model, model_catalog):
        return f"无效的 {catalog_kind} 模型组合：{provider}/{model}"
    return None


def node_source_payload(
    *,
    skill_id: str | uuid.UUID | None,
    skill_version: int | None,
    agent_run_id: str | uuid.UUID | None,
) -> dict[str, Any] | None:
    if skill_id is None and agent_run_id is None:
        return None
    payload: dict[str, Any] = {}
    if skill_id is not None:
        payload["skill_id"] = str(skill_id)
    if skill_version is not None:
        payload["skill_version"] = int(skill_version)
    if agent_run_id is not None:
        payload["agent_run_id"] = str(agent_run_id)
    return payload or None


def stamp_node_source(
    node: dict[str, Any],
    *,
    skill_id: str | uuid.UUID | None,
    skill_version: int | None,
    agent_run_id: str | uuid.UUID | None,
) -> dict[str, Any]:
    out = dict(node)
    source = node_source_payload(
        skill_id=skill_id,
        skill_version=skill_version,
        agent_run_id=agent_run_id,
    )
    if source is not None:
        existing = out.get("source") if isinstance(out.get("source"), dict) else {}
        out["source"] = {**existing, **source}
    return out


def _available_models(
    catalog: dict[str, Any] | None, kind: str
) -> set[tuple[str, str]]:
    payload = catalog if catalog is not None else catalog_payload()
    rows = payload.get(f"{kind}_models") or []
    return {
        (
            str(row.get("provider") or "volcengine"),
            str(row.get("id") or ""),
        )
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }


def _model_pair_available(
    kind: str,
    provider: str,
    model: str,
    catalog: dict[str, Any] | None,
) -> bool:
    return (provider, model) in _available_models(catalog, kind)


def capability_audit(
    *,
    execution_mode: str,
    skill_manifest: CreativeSkillManifestV1 | None,
) -> dict[str, Any]:
    """Bounded audit facts for allowed/denied tools without secrets."""

    allowed = sorted(intersect_allowed_tools(
        execution_mode=execution_mode, skill_manifest=skill_manifest
    ))
    platform = sorted(platform_tool_names())
    denied = [name for name in platform if name not in allowed]
    return {
        "execution_mode": execution_mode,
        "allowed_tools": allowed,
        "denied_tools": denied,
        "allowed_capabilities": (
            list(skill_manifest.allowed_capabilities) if skill_manifest else None
        ),
        "allowed_node_kinds": (
            list(skill_manifest.allowed_node_kinds) if skill_manifest else None
        ),
        "skill_present": skill_manifest is not None,
    }


# Keep a lightweight import-time consistency check for internal tool maps.
assert set(CAPABILITY_BY_TOOL) == platform_tool_names()
