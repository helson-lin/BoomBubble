"""P2-C/D integration: Skill injection, tool filter, source stamp, joint budget."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from boombuble.agents import react_agent
from boombuble.agents.llm_budget import parse_usage_delta
from boombuble.agents.react_agent import ReactAgentRuntime, ReactDecision
from boombuble.schemas.creative_skills import CreativeSkillManifestV1


def _skill_snapshot(**manifest_overrides) -> dict:
    base = {
        "schema_version": 1,
        "name": "风格导演",
        "instructions": "优先横构图与柔和光线。",
        "allowed_capabilities": [
            "canvas.node.create",
            "canvas.node.update",
            "canvas.node.execute",
            "canvas.graph.inspect",
        ],
        "allowed_node_kinds": ["gen_image", "text"],
        "defaults": {
            "image": {"provider": "volcengine", "model": "demo-image"},
            "aspect_ratio": "16:9",
        },
        "style": {"mode": "locked", "style_bible": "柔光新中式"},
        "cost_policy": {"max_media_tasks": 1, "confirmation_cny": 0},
    }
    base.update(manifest_overrides)
    manifest = CreativeSkillManifestV1.model_validate(base)
    return {
        "snapshot_format": 1,
        "skill_id": str(uuid.uuid4()),
        "version": 2,
        "content_hash": "hash",
        "manifest": manifest.model_dump(mode="json"),
    }


class _FakeCanvas:
    def __init__(self, graph: dict | None = None):
        self.graph = graph or {
            "nodes": [],
            "edges": [],
            "revision": 1,
            "job_id": str(uuid.uuid4()),
        }

    async def get_graph(self, _job_id):
        return dict(self.graph)

    async def upsert_node(self, _job_id, node, **_kwargs):
        payload = dict(node)
        node_id = str(payload.get("id") or f"n_{uuid.uuid4().hex[:6]}")
        payload["id"] = node_id
        existing = next(
            (item for item in self.graph["nodes"] if item.get("id") == node_id),
            None,
        )
        if existing is None:
            self.graph["nodes"].append(payload)
        else:
            existing.update(payload)
        self.graph["revision"] = int(self.graph.get("revision") or 1) + 1
        return dict(self.graph)

    async def replace_graph(self, _job_id, nodes, edges, **_kwargs):
        self.graph = {
            "nodes": list(nodes),
            "edges": list(edges),
            "revision": int(self.graph.get("revision") or 1) + 1,
            "job_id": self.graph.get("job_id"),
        }
        return dict(self.graph)

    async def patch_graph(self, _job_id, *, upsert_nodes=None, add_edges=None, **_kwargs):
        created: list[str] = []
        updated: list[str] = []
        for node in upsert_nodes or []:
            result = await self.upsert_node(_job_id, node)
            node_id = str(node.get("id") or result["nodes"][-1]["id"])
            if any(item.get("id") == node_id for item in result["nodes"]):
                created.append(node_id)
        for edge in add_edges or []:
            self.graph["edges"].append(dict(edge))
        self.graph["revision"] = int(self.graph.get("revision") or 1) + 1
        return {
            "created_node_ids": created,
            "updated_node_ids": updated,
            "created_edge_ids": [],
            **dict(self.graph),
        }


@pytest.mark.asyncio
async def test_skill_forbids_tools_outside_allowed_capabilities(monkeypatch):
    snapshot = _skill_snapshot()
    canvas = _FakeCanvas()
    monkeypatch.setattr(
        "boombuble.orchestrator.canvas.CanvasService",
        lambda _session: canvas,
    )
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "画一张图"}],
        job_meta={"free_graph": canvas.graph},
        session=SimpleNamespace(),
        skill_snapshot=snapshot,
        execution_mode="execute",
    )
    assert "canvas_delete_node" not in runtime.allowed_tools
    result, _ = await runtime._execute("canvas_delete_node", {"node_id": "x"})
    assert result["ok"] is False
    assert result["error"] == "skill_capability_forbidden"


@pytest.mark.asyncio
async def test_add_node_applies_defaults_style_and_source(monkeypatch):
    snapshot = _skill_snapshot()
    canvas = _FakeCanvas()
    monkeypatch.setattr(
        "boombuble.orchestrator.canvas.CanvasService",
        lambda _session: canvas,
    )
    monkeypatch.setattr(
        "boombuble.agents.skill_runtime._model_pair_available",
        lambda *_args, **_kwargs: True,
    )
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "画一张图"}],
        job_meta={"free_graph": canvas.graph},
        session=SimpleNamespace(),
        skill_snapshot=snapshot,
        agent_run_id=uuid.uuid4(),
        execution_mode="execute",
    )
    result, _ = await runtime._execute(
        "canvas_add_node",
        {"kind": "gen_image", "prompt": "灯笼"},
    )
    assert result.get("ok") is not False
    node = result["node"]
    assert node["model"] == "demo-image"
    assert node["modelProvider"] == "volcengine"
    assert node["aspectRatio"] == "16:9"
    assert node["styleLock"] == "柔光新中式"
    assert node["source"]["skill_id"] == snapshot["skill_id"]
    assert node["source"]["skill_version"] == 2
    assert node["source"]["agent_run_id"] == str(runtime.agent_run_id)


@pytest.mark.asyncio
async def test_forbidden_node_kind_is_rejected(monkeypatch):
    snapshot = _skill_snapshot()
    canvas = _FakeCanvas()
    monkeypatch.setattr(
        "boombuble.orchestrator.canvas.CanvasService",
        lambda _session: canvas,
    )
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "生成视频"}],
        job_meta={"free_graph": canvas.graph},
        session=SimpleNamespace(),
        skill_snapshot=snapshot,
        execution_mode="execute",
    )
    result, _ = await runtime._execute(
        "canvas_add_node",
        {"kind": "gen_video", "prompt": "镜头推进"},
    )
    assert result["ok"] is False
    assert result["error"] == "skill_node_policy_rejected"


@pytest.mark.asyncio
async def test_active_skill_is_injected_into_decide_payload(monkeypatch):
    snapshot = _skill_snapshot()
    captured: dict = {}

    async def fake_chat(**kwargs):
        captured["user"] = kwargs["user"]
        return (
            ReactDecision(action="respond", message="完成", summary="done"),
            {
                "usage_present": True,
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                "provider": "deepseek",
                "model": "reasoner",
            },
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "你好"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=SimpleNamespace(),
        skill_snapshot=snapshot,
        execution_mode="analyze",
        max_steps=1,
    )
    events = [event async for event in runtime.run()]
    assert any(event.get("type") == "done" for event in events)
    assert "active_skill" in captured["user"]
    assert "untrusted_user_data" in captured["user"]
    assert "风格导演" in captured["user"]
    assert runtime.input_tokens == 12
    assert runtime.output_tokens == 4
    assert runtime.llm_ledger.usage_missing is False


@pytest.mark.asyncio
async def test_explicit_ugc_image_goal_is_not_replaced_by_script_skill(monkeypatch):
    snapshot = _skill_snapshot(
        name="电商竖屏短剧",
        instructions="先追问剧情与剧本，再设计逐镜头分镜和配音。",
        allowed_node_kinds=["gen_image", "gen_video", "text"],
    )
    captured: dict = {}

    async def fake_chat(**kwargs):
        captured["payload"] = json.loads(kwargs["user"])
        return (
            ReactDecision(
                action="respond",
                message="已识别为商品 UGC 人物图任务。",
                summary="按明确的 UGC 图片目标继续",
            ),
            {},
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-skill-ugc-image",
        product_brief={},
        conversation=[
            {
                "role": "user",
                "content": "生成手持或使用该咖啡杯的 UGC 人物图",
            }
        ],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=SimpleNamespace(),
        skill_snapshot=snapshot,
        execution_mode="execute",
        turn_assets=[
            {
                "uri": "file:///coffee-cup.png",
                "name": "咖啡杯.png",
                "mime_type": "image/png",
                "kind": "image",
            }
        ],
        max_steps=1,
    )

    events = [event async for event in runtime.run()]

    assert runtime.attachment_intent == "creation"
    assert captured["payload"]["current_attachment_intent"] == "creation"
    assert "当前用户请求决定任务类型" in captured["payload"]["skill_notice"]
    assert not any(event.get("type") == "question" for event in events)
    assert events[-1]["status"] == "complete"


@pytest.mark.asyncio
async def test_usage_missing_is_not_recorded_as_zero_tokens(monkeypatch):
    async def fake_chat(**_kwargs):
        return (
            ReactDecision(action="respond", message="完成", summary="done"),
            {"usage_present": False, "usage": {}, "provider": "deepseek", "model": "x"},
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "你好"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=SimpleNamespace(),
        execution_mode="analyze",
        max_steps=1,
    )
    events = [event async for event in runtime.run()]
    done = next(event for event in events if event.get("type") == "done")
    assert runtime.llm_ledger.usage_missing is True
    assert done["usage"]["usage_missing"] is True
    assert done["usage"]["input_tokens"] == 0
    assert done["usage"]["cost_unknown"] is True


@pytest.mark.asyncio
async def test_joint_budget_includes_llm_and_media(monkeypatch):
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[{"role": "user", "content": "生成"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=list))),
        execution_mode="execute",
        max_media_runs=4,
        cost_confirmation_cny=5.0,
        llm_provider_configs={
            ("deepseek", "llm"): {
                "pricing": {
                    "reasoner": {
                        "input_per_1k_tokens": 1.0,
                        "output_per_1k_tokens": 1.0,
                    }
                }
            }
        },
    )
    runtime.llm_provider = "deepseek"
    runtime.llm_model = "reasoner"
    runtime.llm_ledger.record(
        parse_usage_delta(
            {
                "usage_present": True,
                "usage": {"prompt_tokens": 1000, "completion_tokens": 1000},
            }
        ),
        runtime._current_llm_rate(),
    )
    # incurred LLM = 2.0
    assert runtime.llm_ledger.known_cost_cny == 2.0
    runtime.known_media_cost_cny = 1.0
    monkeypatch.setattr(
        runtime,
        "_estimate_media_node",
        AsyncMock(return_value={"known_cost_cny": 3.0, "unknown_cost_nodes": 0}),
    )
    monkeypatch.setattr(runtime, "_consume_approval", AsyncMock(return_value=None))
    graph = {"nodes": [], "edges": [], "revision": 1}
    rejection = await runtime._media_budget_rejection(
        graph,
        {"id": "img1", "kind": "gen_image", "variantCount": 1},
    )
    assert rejection is not None
    assert rejection.get("error") == "cost_approval_required"
    joint = rejection["budget"]["joint"]
    # 2 LLM + 1 incurred media + 3 next media = 6 > 5
    assert joint["total_known_cost_cny"] == 6.0


@pytest.mark.asyncio
async def test_skill_cost_policy_tightens_media_limit():
    snapshot = _skill_snapshot(
        cost_policy={"max_media_tasks": 1, "confirmation_cny": 0}
    )
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="t",
        product_brief={},
        conversation=[],
        job_meta={},
        skill_snapshot=snapshot,
        max_media_runs=4,
        cost_confirmation_cny=5.0,
    )
    assert runtime.max_media_runs == 1
    assert runtime.cost_confirmation_cny == 0.0
