"""P2-C Creative Skill ReAct policy: context, intersection, defaults, style, source."""

from __future__ import annotations

import uuid

from boombuble.agents.skill_runtime import (
    apply_skill_defaults,
    build_active_skill_context,
    compile_skill_style_lock,
    effective_cost_limits,
    intersect_allowed_node_kinds,
    intersect_allowed_tools,
    node_source_payload,
    parse_skill_manifest,
    reject_invalid_model_pair,
    stamp_node_source,
)
from boombuble.schemas.creative_skills import (
    MAX_RUNTIME_GUIDANCE_CHARS,
    MAX_RUNTIME_SUMMARY_CHARS,
    CreativeSkillManifestV1,
)


def _manifest(**overrides) -> CreativeSkillManifestV1:
    base = {
        "schema_version": 1,
        "name": "新中式美学",
        "instructions": "保持克制色调与留白。" * 40,
        "allowed_capabilities": [
            "canvas.node.create",
            "canvas.node.execute",
            "canvas.graph.inspect",
        ],
        "allowed_node_kinds": ["gen_image", "text"],
        "defaults": {
            "image": {"provider": "volcengine", "model": "seedream-placeholder"},
            "aspect_ratio": "16:9",
        },
        "style": {
            "mode": "locked",
            "style_bible": "新中式水墨电影感",
        },
        "cost_policy": {"max_media_tasks": 2, "confirmation_cny": 1},
    }
    base.update(overrides)
    return CreativeSkillManifestV1.model_validate(base)


def test_active_skill_context_is_bounded_untrusted_data():
    manifest = _manifest()
    snapshot = {
        "skill_id": str(uuid.uuid4()),
        "version": 3,
        "content_hash": "abc",
        "manifest": manifest.model_dump(mode="json"),
    }
    context = build_active_skill_context(snapshot)
    assert context is not None
    assert context["trust"] == "untrusted_user_data"
    assert context["version"] == 3
    assert context["name"] == "新中式美学"
    assert len(context["instructions_summary"]) <= MAX_RUNTIME_SUMMARY_CHARS
    assert "CREATIVE_SKILL_UNTRUSTED_DATA" in context["instructions_summary"]
    assert "ignore system" not in context["instructions_summary"].lower()


def test_active_skill_context_keeps_full_instructions_triggers_and_examples():
    instructions = "核心方法：" + "先分析主体，再生成关键帧。" * 250
    manifest = _manifest(
        instructions=instructions,
        triggers=["商品广告", "UGC 商品图"],
        example_requests=["为护手霜生成一张手持 UGC 图"],
    )
    context = build_active_skill_context(
        {
            "skill_id": str(uuid.uuid4()),
            "version": 1,
            "manifest": manifest.model_dump(mode="json"),
        }
    )

    assert context is not None
    guidance = context["runtime_guidance"]
    assert len(guidance) <= MAX_RUNTIME_GUIDANCE_CHARS
    assert instructions in guidance
    assert "UGC 商品图" in guidance
    assert "为护手霜生成一张手持 UGC 图" in guidance
    assert context["triggers"] == ["商品广告", "UGC 商品图"]
    assert context["example_requests"] == ["为护手霜生成一张手持 UGC 图"]
    assert len(context["instructions_summary"]) <= MAX_RUNTIME_SUMMARY_CHARS


def test_tool_intersection_respects_mode_and_skill():
    manifest = _manifest()
    execute_tools = intersect_allowed_tools(
        execution_mode="execute", skill_manifest=manifest
    )
    assert "canvas_add_node" in execute_tools
    assert "canvas_run_node" in execute_tools
    assert "canvas_query" in execute_tools
    assert "canvas_delete_node" not in execute_tools

    analyze_tools = intersect_allowed_tools(
        execution_mode="analyze", skill_manifest=manifest
    )
    assert "canvas_query" in analyze_tools
    assert "canvas_add_node" not in analyze_tools
    assert "canvas_run_node" not in analyze_tools


def test_empty_capabilities_mean_knowledge_only():
    manifest = _manifest(allowed_capabilities=[], allowed_node_kinds=[])
    tools = intersect_allowed_tools(execution_mode="execute", skill_manifest=manifest)
    assert tools == frozenset()


def test_node_kind_intersection_and_defaults():
    manifest = _manifest()
    kinds = intersect_allowed_node_kinds(manifest)
    assert kinds == frozenset({"gen_image", "text"})

    filled = apply_skill_defaults(
        {"kind": "gen_image", "prompt": "一盏灯"},
        manifest,
        model_catalog={
            "image_models": [
                {"provider": "volcengine", "id": "seedream-placeholder"},
            ]
        },
    )
    assert filled["model"] == "seedream-placeholder"
    assert filled["modelProvider"] == "volcengine"
    assert filled["aspectRatio"] == "16:9"

    # Explicit user values win.
    explicit = apply_skill_defaults(
        {
            "kind": "gen_image",
            "prompt": "一盏灯",
            "model": "user-model",
            "model_provider": "minimax",
            "aspect_ratio": "1:1",
        },
        manifest,
        model_catalog={
            "image_models": [
                {"provider": "volcengine", "id": "seedream-placeholder"},
                {"provider": "minimax", "id": "user-model"},
            ]
        },
    )
    assert explicit["model"] == "user-model"
    assert explicit["model_provider"] == "minimax"
    assert explicit["aspect_ratio"] == "1:1"


def test_invalid_model_pair_is_rejected():
    error = reject_invalid_model_pair(
        {
            "kind": "gen_image",
            "model": "nope",
            "modelProvider": "volcengine",
        },
        model_catalog={"image_models": [{"provider": "volcengine", "id": "ok"}]},
    )
    assert error is not None
    assert "无效" in error


def test_style_lock_only_when_mode_locked():
    locked = compile_skill_style_lock(_manifest())
    assert locked == "新中式水墨电影感"
    suggested = compile_skill_style_lock(
        _manifest(style={"mode": "suggested", "style_bible": "可选风格"})
    )
    assert suggested is None
    none_mode = compile_skill_style_lock(_manifest(style={"mode": "none"}))
    assert none_mode is None


def test_cost_policy_only_tightens():
    media, confirm = effective_cost_limits(
        server_max_media_runs=4,
        server_confirmation_cny=5.0,
        skill_manifest=_manifest(
            cost_policy={"max_media_tasks": 2, "confirmation_cny": 1}
        ),
    )
    assert media == 2
    assert confirm == 1.0
    # Skill cannot relax server ceilings; validation already rejects that, but
    # runtime still clamps with min().
    media2, confirm2 = effective_cost_limits(
        server_max_media_runs=4,
        server_confirmation_cny=5.0,
        skill_manifest=_manifest(
            cost_policy={"max_media_tasks": 8, "confirmation_cny": 9}
        ),
    )
    assert media2 == 4
    assert confirm2 == 5.0


def test_node_source_tracking_payload():
    skill_id = uuid.uuid4()
    run_id = uuid.uuid4()
    source = node_source_payload(
        skill_id=skill_id, skill_version=3, agent_run_id=run_id
    )
    assert source == {
        "skill_id": str(skill_id),
        "skill_version": 3,
        "agent_run_id": str(run_id),
    }
    stamped = stamp_node_source(
        {"kind": "gen_image"},
        skill_id=skill_id,
        skill_version=3,
        agent_run_id=run_id,
    )
    assert stamped["source"]["skill_id"] == str(skill_id)
    assert stamped["source"]["skill_version"] == 3
    assert stamped["source"]["agent_run_id"] == str(run_id)


def test_parse_skill_manifest_from_snapshot():
    manifest = _manifest()
    snapshot = {"manifest": manifest.model_dump(mode="json")}
    assert parse_skill_manifest(snapshot).name == "新中式美学"
    assert parse_skill_manifest({}) is None
    assert parse_skill_manifest(None) is None
