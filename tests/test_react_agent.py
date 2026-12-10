import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from boombuble.agents import react_agent
from boombuble.agents.react_agent import ReactAgentRuntime, ReactDecision
from boombuble.agents.turn_contract import SCRIPT_BREAKDOWN_GUIDANCE, GoalSpec
from boombuble.orchestrator.canvas import CanvasService


def _mock_node_execution(monkeypatch, output):
    del output
    mock = AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4(), status="pending"))

    class Service:
        def __init__(self, _session):
            pass

        async def enqueue_explicit(self, *args, **kwargs):
            task = await mock(*args, **kwargs)
            task.client_request_id = kwargs.get("client_request_id")
            return task

        async def list(self, _job_id):
            return []

    monkeypatch.setattr(react_agent, "CanvasTaskService", Service)
    return mock


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def scalar_one_or_none(self):
        return self._row


class _FakeSession:
    def __init__(self, job):
        self.job = job

    async def execute(self, *_args, **_kwargs):
        return _FakeResult(self.job)

    async def commit(self):
        return None

    async def get(self, *_args, **_kwargs):
        return None


def _canvas_job(nodes):
    return SimpleNamespace(
        id=uuid.uuid4(),
        meta={
            "work_mode": "agent",
            "free_graph": {"nodes": nodes, "edges": []},
        },
    )


def test_react_decision_normalizes_excess_clarifying_options():
    decision = ReactDecision.model_validate(
        {
            "action": "ask",
            "message": "你想推广哪类产品？",
            "options": [
                "智能手表/手环",
                "手机/平板",
                "耳机/音箱",
                "智能家居",
                "其他产品",
                "智能家居",
                " ",
            ],
        }
    )

    assert decision.options == [
        "智能手表/手环",
        "手机/平板",
        "耳机/音箱",
        "其他产品",
    ]


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("您希望如何拆解这个侦探剧本？请选择：", ["按角色、场景和道具拆解", "按镜头顺序拆解"]),
        ("需要确定画风", ["写实摄影", "电影概念风"]),
        ("您希望使用什么比例？", ["竖屏 9:16", "横屏 16:9"]),
        ("缺少一个关键条件，请选择", ["由 Agent 推荐", "使用常见默认值"]),
    ],
)
def test_react_decision_supplies_choices_when_ask_omits_options(message, expected):
    decision = ReactDecision(action="ask", message=message)

    assert decision.options[:2] == expected


def test_react_decision_enforces_per_tool_input_contracts():
    valid = ReactDecision(
        action="tool",
        tool_name="canvas_connect",
        tool_input={"from": "image", "to": "video"},
    )
    assert valid.tool_input == {"from": "image", "to": "video"}

    with pytest.raises(ValueError, match="kind"):
        ReactDecision(
            action="tool",
            tool_name="canvas_add_node",
            tool_input={"prompt": "missing kind"},
        )
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        ReactDecision(
            action="tool",
            tool_name="canvas_query",
            tool_input={"invented": True},
        )
    with pytest.raises(ValueError, match="edge_id or both from and to"):
        ReactDecision(
            action="tool",
            tool_name="canvas_disconnect",
            tool_input={"from": "image"},
        )


def test_script_breakdown_cards_require_independent_text_nodes_and_scene_duration():
    assert "多个独立的 text 节点" in SCRIPT_BREAKDOWN_GUIDANCE
    assert "角色、道具和场景不可合并" in SCRIPT_BREAKDOWN_GUIDANCE
    assert "duration_sec=15" in SCRIPT_BREAKDOWN_GUIDANCE
    assert "domain_notes" in react_agent.REACT_SYSTEM

    cards = [
        ReactDecision(
            action="tool",
            tool_name="canvas_add_node",
            tool_input={
                "kind": "text",
                "title": "角色卡 · 林默",
                "content": "身份：调查记者",
            },
        ),
        ReactDecision(
            action="tool",
            tool_name="canvas_add_node",
            tool_input={
                "kind": "text",
                "title": "道具卡 · 旧钥匙",
                "content": "功能：打开地下室铁门",
            },
        ),
        ReactDecision(
            action="tool",
            tool_name="canvas_add_node",
            tool_input={
                "kind": "text",
                "title": "场景卡 01 · 雨夜街道",
                "content": "时间：深夜；动作：林默追踪黑影",
                "duration_sec": 15,
            },
        ),
    ]

    assert [card.tool_input["kind"] for card in cards] == ["text", "text", "text"]
    assert cards[2].tool_input["duration_sec"] == 15


def test_agent_requires_user_ratio_before_creating_images():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-ratio-required",
        product_brief={},
        conversation=[{"role": "user", "content": "为五个角色分别生成角色设定图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    node = runtime._apply_requested_image_ratio(
        {
            "kind": "gen_image",
            "title": "角色设定图-小兔子",
            "reference_role": "character",
            "aspect_ratio": "4:3",
        }
    )

    assert node is None


@pytest.mark.asyncio
async def test_canvas_patch_commits_nodes_and_edges_together(monkeypatch):
    job = _canvas_job([])
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-patch",
        product_brief={},
        conversation=[{"role": "user", "content": "生成一张 1:1 产品图再接视频"}],
        job_meta=job.meta,
        session=session,
        execution_mode="execute",
    )

    class Canvas:
        def __init__(self, _session):
            self.graph = {"nodes": [], "edges": [], "revision": 1}

        async def get_graph(self, _job_id):
            return dict(self.graph)

        async def patch_graph(self, _job_id, *, upsert_nodes=None, add_edges=None, **_kwargs):
            for node in upsert_nodes or []:
                payload = dict(node)
                payload.setdefault("id", f"n_{len(self.graph['nodes'])}")
                self.graph["nodes"].append(payload)
            created_edges = []
            for edge in add_edges or []:
                item = {
                    "id": f"e_{edge['from']}_{edge['to']}",
                    "from": edge["from"],
                    "to": edge["to"],
                    "fromPort": edge.get("from_port"),
                    "toPort": edge.get("to_port"),
                }
                self.graph["edges"].append(item)
                created_edges.append(item["id"])
            self.graph["revision"] += 1
            return {
                "created_node_ids": [str(item.get("id")) for item in upsert_nodes or []],
                "updated_node_ids": [],
                "created_edge_ids": created_edges,
                **self.graph,
            }

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    output, _ = await runtime._execute(
        "canvas_patch",
        {
            "create_nodes": [
                {"id": "hero", "kind": "gen_image", "prompt": "产品", "aspect_ratio": "1:1"},
                {"id": "clip", "kind": "gen_video", "prompt": "推进", "duration_sec": 5},
            ],
            "create_edges": [
                {"from": "hero", "to": "clip", "from_port": "image", "to_port": "first_frame"}
            ],
        },
    )
    assert output.get("ok") is not False
    assert output["created_node_ids"] == ["hero", "clip"]
    assert output["revision"] == 2
    assert len(output["edges"]) == 1


@pytest.mark.asyncio
async def test_canvas_update_node_preserves_ratio_when_patch_does_not_touch_it(monkeypatch):
    existing = {
        "id": "hero",
        "kind": "gen_image",
        "title": "旧标题",
        "aspectRatio": "16:9",
    }
    job = _canvas_job([existing])

    class Canvas:
        graph = {"nodes": [dict(existing)], "edges": [], "revision": 1}

        def __init__(self, _session):
            pass

        async def get_graph(self, _job_id):
            return {**self.graph, "nodes": [dict(node) for node in self.graph["nodes"]]}

        async def upsert_node(self, _job_id, node, **_kwargs):
            self.graph["nodes"] = [
                {**item, **node} if item["id"] == node["id"] else item
                for item in self.graph["nodes"]
            ]
            return await self.get_graph(_job_id)

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="update-preserve-ratio",
        product_brief={},
        conversation=[{"role": "user", "content": "把标题改成新标题"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    output, _ = await runtime._execute(
        "canvas_update_node", {"node_id": "hero", "title": "新标题"}
    )

    assert output["node"]["aspectRatio"] == "16:9"


@pytest.mark.asyncio
async def test_canvas_update_node_rejects_unconfirmed_ratio_and_image_kind_conversion(monkeypatch):
    existing = {"id": "card", "kind": "text", "title": "角色卡"}
    job = _canvas_job([existing])

    class Canvas:
        writes = 0

        def __init__(self, _session):
            pass

        async def get_graph(self, _job_id):
            return {"nodes": [dict(existing)], "edges": [], "revision": 1}

        async def upsert_node(self, *_args, **_kwargs):
            self.writes += 1
            raise AssertionError("rejected updates must not write")

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="update-image-conversion",
        product_brief={},
        conversation=[{"role": "user", "content": "把这个节点改成图片节点"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    converted, _ = await runtime._execute(
        "canvas_update_node", {"node_id": "card", "kind": "gen_image"}
    )

    assert converted["error"] == "image_aspect_ratio_required"
    assert Canvas.writes == 0


@pytest.mark.asyncio
async def test_canvas_update_confirmed_ratio_clears_conflicting_existing_pixel_size(monkeypatch):
    existing = {
        "id": "hero",
        "kind": "gen_image",
        "aspectRatio": "1:1",
        "imageSize": "1024x1024",
    }
    job = _canvas_job([existing])

    class Canvas:
        graph = {"nodes": [dict(existing)], "edges": [], "revision": 1}

        def __init__(self, _session):
            pass

        async def get_graph(self, _job_id):
            return {**self.graph, "nodes": [dict(node) for node in self.graph["nodes"]]}

        async def upsert_node(self, _job_id, node, **_kwargs):
            self.graph["nodes"] = [{**self.graph["nodes"][0], **node}]
            return await self.get_graph(_job_id)

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="update-clear-size",
        product_brief={},
        conversation=[{"role": "user", "content": "改成 16:9"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    output, _ = await runtime._execute(
        "canvas_update_node",
        {"node_id": "hero", "aspect_ratio": "4:3", "image_size": "1024x1024"},
    )

    assert output["node"]["aspectRatio"] == "16:9"
    assert output["node"]["imageSize"] == ""


@pytest.mark.asyncio
async def test_canvas_patch_validates_repeated_updates_against_effective_state(monkeypatch):
    existing = {"id": "card", "kind": "text", "title": "角色卡"}
    job = _canvas_job([existing])

    class Canvas:
        writes = 0

        def __init__(self, _session):
            pass

        async def get_graph(self, _job_id):
            return {"nodes": [dict(existing)], "edges": [], "revision": 1}

        async def patch_graph(self, *_args, **_kwargs):
            self.writes += 1
            raise AssertionError("the whole rejected batch must be atomic")

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="patch-effective-state",
        product_brief={},
        conversation=[{"role": "user", "content": "生成 9:16 的角色设定图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    output, _ = await runtime._execute(
        "canvas_patch",
        {
            "update_nodes": [
                {"node_id": "card", "kind": "gen_image", "prompt": "侦探角色外形"},
                {"node_id": "card", "title": "侦探宣传海报"},
            ]
        },
    )

    assert output["error"] == "character_sheet_required"
    assert Canvas.writes == 0


@pytest.mark.asyncio
async def test_canvas_patch_applies_updates_after_created_node_admission(monkeypatch):
    job = _canvas_job([])

    class Canvas:
        submitted = []

        def __init__(self, _session):
            pass

        async def get_graph(self, _job_id):
            return {"nodes": [], "edges": [], "revision": 1}

        async def patch_graph(self, _job_id, *, upsert_nodes=None, **_kwargs):
            Canvas.submitted[:] = [dict(node) for node in upsert_nodes or []]
            merged = {}
            for node in Canvas.submitted:
                merged = {**merged, **node}
            return {
                "nodes": [merged],
                "edges": [],
                "revision": 2,
                "created_node_ids": ["hero"],
                "updated_node_ids": ["hero"],
                "created_edge_ids": [],
            }

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="patch-create-then-update",
        product_brief={},
        conversation=[{"role": "user", "content": "生成一张 9:16 角色图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    output, _ = await runtime._execute(
        "canvas_patch",
        {
            "create_nodes": [
                {"id": "hero", "kind": "gen_image", "prompt": "角色"}
            ],
            "update_nodes": [
                {"node_id": "hero", "aspect_ratio": "4:3"}
            ],
        },
    )

    assert output["revision"] == 2
    assert Canvas.submitted[0]["aspectRatio"] == "9:16"
    assert Canvas.submitted[1]["aspectRatio"] == "9:16"
    assert output["nodes"][0]["aspectRatio"] == "9:16"


@pytest.mark.asyncio
async def test_missing_image_ratio_waits_before_coordinator(monkeypatch):
    chat = AsyncMock()
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-ratio-contract",
        product_brief={},
        conversation=[{"role": "user", "content": "为五个角色分别生成角色设定图"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=_FakeSession(_canvas_job([])),
        execution_mode="execute",
    )

    events = [event async for event in runtime.run()]

    chat.assert_not_awaited()
    assert events[-1]["status"] == "waiting"
    question = next(
        event for event in events if event.get("type") == "question"
    )
    assert "角色设定图" in str(question.get("message") or "")
    assert "宣传海报" in str(question.get("message") or "")


@pytest.mark.asyncio
async def test_analyze_character_sheet_request_does_not_follow_failed_video(
    monkeypatch,
):
    chat = AsyncMock()
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    job = _canvas_job(
        [
            {
                "id": "script",
                "kind": "text",
                "title": "剧本",
                "status": "success",
                "content": "名画大劫案" * 20,
            },
            {
                "id": "clip",
                "kind": "gen_video",
                "title": "短片",
                "status": "failed",
                "message": "缺少已生成的参考图",
            },
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-character-not-video",
        product_brief={},
        conversation=[
            {
                "role": "assistant",
                "content": "视频生成未成功：gen_video 缺少已生成的参考图",
            },
            {"role": "user", "content": "帮我生成角色设定图卡片"},
        ],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="analyze",
    )

    events = [event async for event in runtime.run()]

    chat.assert_not_awaited()
    assert runtime.turn_contract.request_kind == "character_sheet"
    assert runtime.turn_contract.goal == "帮我生成角色设定图卡片"
    assert events[-1]["status"] == "complete"
    assert any(
        event.get("type") == "tool.result"
        and event.get("output", {}).get("error") == "agent_execution_mode_forbidden"
        for event in events
    )
    reply = next(
        str(event.get("message") or "")
        for event in events
        if event.get("type") == "message.done"
    )
    assert "角色设定图" in reply
    assert "不是继续生成或修复视频" in reply


@pytest.mark.asyncio
async def test_execute_character_sheet_payload_includes_script_and_forbids_poster(
    monkeypatch,
):
    payloads: list[dict] = []

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return (
            ReactDecision(
                action="respond",
                summary="先列出人设拆分",
                message="将按角色分别出设定图。",
            ),
            {},
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    script = "林默是调查记者，穿深色风衣。陈舟是古董商，金丝眼镜。"
    job = _canvas_job(
        [
            {
                "id": "script",
                "kind": "text",
                "title": "剧本",
                "status": "success",
                "content": script,
            }
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-character-sheet-execute",
        product_brief={},
        conversation=[{"role": "user", "content": "帮我生成 1:1 角色设定卡"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="execute",
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["status"] == "complete"
    payload = payloads[0]
    assert payload["contract"]["request_kind"] == "character_sheet"
    assert payload["source_texts"][0]["content"] == script
    assert "每个角色一个独立节点" in payload["contract"]["instruction"]
    assert "宣传图" in payload["contract"]["instruction"]
    assert "video_model_capabilities" not in payload


@pytest.mark.asyncio
async def test_interpret_summarizes_character_sheets_before_orchestration(monkeypatch):
    payloads: list[dict] = []
    specs = iter(
        [
            GoalSpec(
                summary="为林默、陈舟各生成一张角色设定图，不做宣传海报",
                request_kind="character_sheet",
                units="per_character",
                out_of_scope=["剧本宣传图", "重跑视频"],
            ),
            ReactDecision(
                action="respond",
                summary="按人设拆分",
                message="将为林默和陈舟分别出设定图。",
            ),
        ]
    )

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return next(specs), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job(
        [
            {
                "id": "script",
                "kind": "text",
                "title": "剧本",
                "status": "success",
                "content": "林默是调查记者。陈舟是古董商。",
            }
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-interpret-sheet",
        product_brief={},
        conversation=[{"role": "user", "content": "帮我生成 1:1 角色设定卡"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="execute",
        interpret_goal=True,
    )

    events = [event async for event in runtime.run()]
    assert events[-1]["status"] == "complete"
    interpret = next(event for event in events if event.get("stage") == "interpret")
    assert interpret["output"]["request_kind"] == "character_sheet"
    assert interpret["output"]["units"] == "per_character"
    assert runtime.turn_contract.goal.startswith("为林默")
    summaries = [
        str(event.get("message") or "")
        for event in events
        if event.get("type") == "message.done"
    ]
    assert any("角色设定图" in item for item in summaries)
    assert payloads[1]["contract"]["interpreted"] is True


@pytest.mark.asyncio
async def test_ratio_followup_does_not_reopen_character_sheet_purpose(monkeypatch):
    payloads: list[dict] = []
    decisions = iter(
        [
            GoalSpec(
                summary="生成一张 9:16 竖图",
                request_kind="image",
                units="single",
                needs_clarification=True,
                question="你希望这张 9:16 竖图用于什么？",
                options=["角色展示", "宣传海报"],
                question_status="not_needed",
                turn_relation="clarification_answer",
                confirmed_aspect_ratio="9:16",
            ),
            ReactDecision(
                action="respond",
                summary="沿用角色设定卡目标",
                message="将继续为每个角色分别生成 9:16 设定图。",
            ),
        ]
    )

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return next(decisions), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-ratio-followup",
        product_brief={},
        conversation=[
            {"role": "user", "content": "帮我生成角色设定卡"},
            {
                "role": "assistant",
                "content": "角色设定图（每个角色一张）用什么比例？",
            },
            {"role": "user", "content": "9:16 竖图"},
        ],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="execute",
        interpret_goal=True,
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["status"] == "complete"
    assert not any(event.get("type") == "question" for event in events)
    assert runtime.turn_contract.request_kind == "character_sheet"
    assert runtime.turn_contract.goal == "帮我生成角色设定卡"
    assert runtime.turn_contract.aspect_ratio == "9:16"
    assert payloads[0]["user_message"] == "帮我生成角色设定卡"
    assert payloads[0]["latest_user_message"] == "9:16 竖图"
    assert payloads[0]["confirmed_constraints"]["aspect_ratio"] == "9:16"
    assert payloads[-1]["contract"]["request_kind"] == "character_sheet"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("conversation", "interpreted_summary", "relation", "must_include", "must_exclude"),
    [
        (
            [
                {"role": "user", "content": "写一个猫狗日常短剧"},
                {"role": "assistant", "content": "希望是什么基调？"},
                {"role": "user", "content": "轻松搞笑，但不要拟人说话"},
                {"role": "assistant", "content": "这是第一版。"},
                {"role": "user", "content": "重新设计，冲突来得更早"},
                {"role": "assistant", "content": "这是第二版。"},
                {"role": "user", "content": "不满意，结尾再温暖一点"},
            ],
            "重写猫狗日常短剧：轻松搞笑，不拟人说话，冲突提前，结尾温暖",
            "revision",
            "轻松搞笑，但不要拟人说话",
            "",
        ),
        (
            [
                {"role": "user", "content": "写一个猫狗日常短剧"},
                {"role": "assistant", "content": "这是第一版。"},
                {
                    "role": "user",
                    "content": "把这段产品说明改写成三句卖点：续航两天，支持快充",
                },
            ],
            "把产品说明改写成三句卖点：续航两天，支持快充",
            "new_task",
            "把这段产品说明改写成三句卖点",
            "猫狗日常短剧",
        ),
    ],
)
async def test_runtime_interpret_and_decide_preserve_turn_boundaries(
    monkeypatch, conversation, interpreted_summary, relation, must_include, must_exclude
):
    payloads: list[dict] = []
    responses = iter(
        [
            GoalSpec(
                summary=interpreted_summary,
                request_kind="text",
                units="single",
                turn_relation=relation,
            ),
            ReactDecision(
                action="respond",
                summary="完成当前文本请求",
                message=interpreted_summary,
            ),
        ]
    )

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return next(responses), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-turn-boundaries",
        product_brief={},
        conversation=conversation,
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="execute",
        interpret_goal=True,
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["status"] == "complete"
    assert runtime.turn_contract.goal == interpreted_summary
    assert runtime.turn_contract.turn_relation == relation
    assert must_include in json.dumps(payloads[0]["dialogue"], ensure_ascii=False)
    if must_exclude:
        assert must_exclude not in payloads[0]["user_message"]
        assert must_exclude not in runtime.turn_contract.goal
    assert payloads[0]["latest_delivery_context"] == conversation[-2]["content"]
    assert payloads[1]["contract"]["goal"] == interpreted_summary
    assert payloads[1]["contract"]["turn_relation"] == relation


def test_agent_explicit_turn_ratio_controls_related_character_images():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-explicit-character-ratio",
        product_brief={},
        conversation=[{"role": "user", "content": "生成一组 16:9 的角色设定图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    node = runtime._apply_requested_image_ratio(
        {
            "kind": "gen_image",
            "title": "角色设定图-小鸟",
            "reference_role": "character",
            "aspect_ratio": "1:1",
        }
    )

    assert node is not None
    assert node["aspectRatio"] == node["aspect_ratio"] == "16:9"


@pytest.mark.asyncio
async def test_character_sheet_executor_rejects_promotional_poster(monkeypatch):
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-reject-poster",
        product_brief={},
        conversation=[{"role": "user", "content": "帮我生成 9:16 角色设定卡"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="execute",
    )
    assert runtime.turn_contract.request_kind == "character_sheet"

    class Canvas:
        def __init__(self, _session):
            self.graph = {"nodes": [], "edges": [], "revision": 1}

        async def get_graph(self, _job_id):
            return dict(self.graph)

        async def upsert_node(self, _job_id, node, **_kwargs):
            payload = dict(node)
            payload.setdefault("id", f"n_{len(self.graph['nodes'])}")
            self.graph["nodes"].append(payload)
            self.graph["revision"] += 1
            return dict(self.graph)

    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", Canvas)
    output, _ = await runtime._execute(
        "canvas_add_node",
        {
            "kind": "gen_image",
            "title": "9:16 竖版宣传图",
            "prompt": "昏暗美术馆，聚光灯下的空画框和侦探背影",
        },
    )
    assert output["ok"] is False
    assert output["error"] == "character_sheet_required"
    assert output.get("nodes") in (None, []) or "宣传图" not in str(
        [item.get("title") for item in output.get("nodes") or []]
    )

    ok, _ = await runtime._execute(
        "canvas_add_node",
        {
            "kind": "gen_image",
            "title": "角色设定图 · 侦探",
            "prompt": "30岁男侦探，深色风衣，侧光半身人设",
        },
    )
    assert ok.get("ok") is not False
    assert ok["node"]["referenceRole"] == "character"


def test_agent_accepts_user_selected_orientation_as_ratio():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-orientation-ratio",
        product_brief={},
        conversation=[{"role": "user", "content": "都使用竖图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    node = runtime._apply_requested_image_ratio(
        {
            "kind": "gen_image",
            "title": "场景图-码头",
            "reference_role": "scene",
            "aspect_ratio": "1:1",
        }
    )

    assert node is not None
    assert node["aspectRatio"] == node["aspect_ratio"] == "9:16"


async def test_canvas_add_node_rejects_model_guessed_ratio_without_user_choice():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-reject-guessed-ratio",
        product_brief={},
        conversation=[{"role": "user", "content": "为两个角色生成设定图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    result, _ = await runtime._execute(
        "canvas_add_node",
        {
            "kind": "gen_image",
            "title": "角色设定图-小兔子",
            "reference_role": "character",
            "aspect_ratio": "4:3",
        },
    )

    assert result["error"] == "image_aspect_ratio_required"
    assert result["options"] == ["1:1 方图", "9:16 竖图", "16:9 横图"]
    assert result["nodes"] == []


def test_large_canvas_context_stays_structured_and_bounded():
    nodes = [
        {
            "id": f"node-{index}",
            "kind": "gen_image",
            "title": f"镜头 {index}",
            "status": "failed" if index == 199 else "success",
            "prompt": "长提示词" * 300,
            "outputUri": f"file:///jobs/{index}.png",
        }
        for index in range(200)
    ]
    edges = [
        {"id": f"edge-{index}", "from": f"node-{index}", "to": f"node-{index + 1}"}
        for index in range(199)
    ]

    context = react_agent._canvas_context(
        {"nodes": nodes, "edges": edges, "revision": 12}, char_budget=8000
    )

    assert context["revision"] == 12
    assert context["node_count"] == 200
    assert context["edge_count"] == 199
    assert context["nodes"][0]["id"] == "node-199"
    assert all(isinstance(item, dict) for item in context["nodes"])
    assert context["truncated"]["nodes"] > 0
    assert context["node_index"]
    assert "summary" not in context
    assert len(json.dumps(context, ensure_ascii=False)) < 10000


async def test_agent_rejects_single_video_node_longer_than_model_limit(configured_providers):
    # The node names a concrete volcengine model, and this test asserts the
    # duration limit rejects it — not that the catalog hides an unconfigured
    # provider, which would reject it one step earlier for the wrong reason.
    job = _canvas_job([])
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-video-constraints",
        product_brief={},
        conversation=[{"role": "user", "content": "生成 60 秒视频"}],
        job_meta=job.meta,
        session=session,
    )

    output, artifacts = await runtime._execute(
        "canvas_add_node",
        {
            "kind": "gen_video",
            "model": "doubao-seedance-2-0-mini-260615",
            "model_provider": "volcengine",
            "duration_sec": 60,
            "video_resolution": "720p",
            "aspect_ratio": "9:16",
        },
    )

    assert output["ok"] is False
    assert output["error"] == "video_model_constraint"
    assert "拆成多个视频节点" in output["instruction"]
    assert output["nodes"] == []
    assert artifacts == []


async def test_attachment_without_explicit_goal_asks_before_canvas_mutation(monkeypatch):
    chat = AsyncMock()
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-attachment-intent",
        product_brief={},
        conversation=[{"role": "user", "content": "这是剧本"}],
        job_meta={},
        turn_attachments=[
            {"uri": "file:///script.md", "name": "第一集剧本.md", "mime_type": "text/markdown"}
        ],
    )

    events = [event async for event in runtime.run()]

    assert {
        "type": "question",
        "question_kind": "clarification",
        "message": "我已收到《第一集剧本.md》。你希望我先怎么处理？",
        "options": ["阅读并总结", "提取关键信息", "基于内容创作", "作为后续参考"],
    } in events
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "waiting"
    assert "usage" in events[-1]
    assert not any(event.get("type") == "tool.call" for event in events)
    chat.assert_not_awaited()


async def test_visual_attachment_without_goal_asks_neutral_image_question(monkeypatch):
    chat = AsyncMock()
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-visual-attachment-intent",
        product_brief={},
        conversation=[{"role": "user", "content": "参考图"}],
        job_meta={},
        turn_attachments=[
            {
                "uri": "file:///coffee-cup.png",
                "name": "咖啡杯.png",
                "mime_type": "image/png",
                "kind": "image",
            }
        ],
    )

    events = [event async for event in runtime.run()]

    assert {
        "type": "question",
        "question_kind": "clarification",
        "message": "我已收到《咖啡杯.png》。你希望我怎么使用这张图片？",
        "options": ["分析图片", "基于图片生成新图", "编辑图片", "作为生成参考"],
    } in events
    assert events[-1]["status"] == "waiting"
    chat.assert_not_awaited()


async def test_explicit_attachment_creation_goal_reaches_agent(monkeypatch):
    payloads: list[dict] = []

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return (
            ReactDecision(
                action="respond",
                summary="已确认生成目标",
                message="我会按三个关键场景准备分镜图。",
            ),
            {},
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-explicit-attachment-goal",
        product_brief={},
        conversation=[{"role": "user", "content": "根据这个剧本生成三张 9:16 分镜图"}],
        job_meta={},
        turn_attachments=[
            {"uri": "file:///script.md", "name": "第一集剧本.md", "mime_type": "text/markdown"}
        ],
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "complete"
    assert not any(event.get("stage") == "completion_guard" for event in events)
    assert "usage" in events[-1]
    assert payloads[0]["current_attachment_intent"] == "creation"
    assert payloads[0]["allowed_commands"]["canvas_add_node"]["required"] == ["kind"]
    assert "canvas_query" not in payloads[0]["allowed_commands"]
    assert "canvas_patch" in payloads[0]["allowed_commands"]
    assert payloads[0]["contract"]["constraints"]["aspect_ratio"] == "9:16"
    assert payloads[0]["contract"]["goal"]
    assert payloads[0]["contract"]["request_kind"] == "image"
    assert "video_model_capabilities" not in payloads[0]


async def test_script_image_request_confirms_relevant_visual_scope(monkeypatch):
    chat = AsyncMock()
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-attachment-visual-scope",
        product_brief={},
        conversation=[{"role": "user", "content": "根据这个剧本生成图片"}],
        job_meta={},
        turn_attachments=[
            {"uri": "file:///script.md", "name": "第一集剧本.md", "mime_type": "text/markdown"}
        ],
    )

    events = [event async for event in runtime.run()]

    assert {
        "type": "question",
        "question_kind": "clarification",
        "message": (
            "生成《第一集剧本.md》相关图片前，需要先确定图片与剧本的对应范围。你想先做哪一类？"
        ),
        "options": ["角色设定图", "场景图", "逐镜头分镜图", "先分析剧本"],
    } in events
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "waiting"
    assert "usage" in events[-1]
    chat.assert_not_awaited()


async def test_read_only_attachment_turn_cannot_mutate_canvas():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-read-only-attachment",
        product_brief={},
        conversation=[{"role": "user", "content": "帮我总结这个剧本"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode="analyze",
        turn_attachments=[
            {"uri": "file:///script.md", "name": "第一集剧本.md", "mime_type": "text/markdown"}
        ],
    )

    output, artifacts = await runtime._execute(
        "canvas_add_node",
        {"kind": "text", "title": "剧本", "content": "原始剧本正文"},
    )

    assert output["ok"] is False
    assert output["error"] == "agent_execution_mode_forbidden"
    assert output["nodes"] == []
    assert artifacts == []


async def test_agent_cannot_connect_entire_script_to_media_prompt():
    job = _canvas_job(
        [
            {
                "id": "script_text",
                "kind": "text",
                "title": "第一集剧本",
                "content": "场景一：雨夜码头。场景二：清晨车站。",
            },
            {
                "id": "scene_image",
                "kind": "gen_image",
                "title": "场景图",
                "prompt": "雨夜码头，远景",
            },
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-script-media-edge",
        product_brief={},
        conversation=[{"role": "user", "content": "根据剧本生成场景图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    output, artifacts = await runtime._execute(
        "canvas_connect",
        {"from": "script_text", "to": "scene_image"},
    )

    assert output["ok"] is False
    assert output["error"] == "agent_text_media_connection_forbidden"
    assert output["edges"] == []
    assert artifacts == []


async def test_agent_cannot_initialize_canvas_with_script_media_edge():
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-script-media-init",
        product_brief={},
        conversation=[{"role": "user", "content": "根据剧本生成 16:9 场景图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )
    nodes = [
        {"id": "script_text", "kind": "text", "content": "第一集剧本"},
        {"id": "scene_image", "kind": "gen_image", "prompt": "雨夜码头"},
    ]

    output, artifacts = await runtime._execute(
        "canvas_init",
        {
            "nodes": nodes,
            "edges": [{"from": "script_text", "to": "scene_image"}],
        },
    )

    assert output["ok"] is False
    assert output["error"] == "agent_text_media_connection_forbidden"
    assert output["nodes"] == []
    assert output["edges"] == []
    assert artifacts == []


async def test_react_runtime_observes_tool_result_before_responding(monkeypatch):
    decisions = iter(
        [
            ReactDecision(
                action="tool",
                summary="先在画布添加生图节点",
                tool_name="canvas_add_node",
                tool_input={
                    "kind": "gen_image",
                    "prompt": "雨夜街头的年轻角色",
                },
            ),
            ReactDecision(
                action="respond",
                summary="画布编排完成，可以交付",
                message="画布节点已就绪，可以继续调整。",
            ),
        ]
    )

    async def fake_chat_structured(**_kwargs):
        return next(decisions), {"model": "test"}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat_structured)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-test",
        product_brief={},
        conversation=[{"role": "user", "content": "生成一张 1:1 雨夜角色图"}],
        job_meta={},
    )
    runtime._execute = AsyncMock(  # type: ignore[method-assign]
        return_value=(
            {"message": "节点已添加", "nodes": []},
            [{"artifact_type": "cover", "uri": "file:///tmp/test.jpg"}],
        )
    )

    events = [event async for event in runtime.run()]
    types = [event["type"] for event in events]

    assert types.index("tool.call") < types.index("tool.result")
    assert types.index("tool.result") < types.index("message.done")
    assert any(
        event.get("type") == "tool.result" and event.get("status") == "success" for event in events
    )
    assert (
        "".join(
            str(event.get("delta") or "")
            for event in events
            if event.get("type") == "message.delta"
        )
        == "画布节点已就绪，可以继续调整。"
    )


async def test_react_runtime_heartbeats_then_times_out_stalled_model(monkeypatch):
    cancelled = asyncio.Event()

    async def stalled_chat(**_kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(react_agent, "chat_structured", stalled_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-timeout",
        product_brief={},
        conversation=[{"role": "user", "content": "hi"}],
        job_meta={},
        step_timeout_sec=0.04,
        heartbeat_interval_sec=0.01,
    )
    events = [event async for event in runtime.run()]

    assert any(event.get("type") == "heartbeat" for event in events)
    error = next(event for event in events if event.get("type") == "error")
    assert "超时" in str(error.get("message") or "")
    assert error.get("failure_stage") == "decide.timeout"
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "failed"
    assert events[-1].get("failure_stage") == "decide.timeout"
    assert "usage" in events[-1]
    assert cancelled.is_set()


async def test_canvas_add_node_returns_authoritative_node_id():
    job = _canvas_job([])
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-authoritative-node-id",
        product_brief={},
        conversation=[{"role": "user", "content": "生成 1:1 角色图"}],
        job_meta=job.meta,
        session=session,
    )

    output, _artifacts = await runtime._execute(
        "canvas_add_node",
        {"kind": "gen_image", "title": "角色图", "prompt": "一位角色"},
    )

    assert output["node_id"]
    assert output["node"]["id"] == output["node_id"]
    assert output["node_id"] == output["nodes"][0]["id"]


async def test_missing_run_node_returns_available_nodes_instead_of_crashing():
    existing_id = "real_node"
    job = _canvas_job(
        [
            {
                "id": existing_id,
                "kind": "gen_image",
                "title": "真实节点",
                "status": "idle",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-missing-node",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=session,
    )

    output, artifacts = await runtime._execute("canvas_run_node", {"node_id": "fn_cfd1be7e"})

    assert output["ok"] is False
    assert output["error"] == "node_not_found"
    assert output["requested_node_id"] == "fn_cfd1be7e"
    assert output["available_nodes"] == [
        {
            "node_id": existing_id,
            "kind": "gen_image",
            "title": "真实节点",
            "status": "idle",
        }
    ]
    assert artifacts == []


async def test_react_runtime_exposes_limit_and_continuation_context(monkeypatch):
    first_decision = ReactDecision(
        action="tool",
        summary="先查询画布状态",
        tool_name="canvas_query",
        tool_input={},
    )

    async def first_chat(**_kwargs):
        return first_decision, {"model": "test"}

    monkeypatch.setattr(react_agent, "chat_structured", first_chat)
    first_runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-limit",
        product_brief={},
        conversation=[{"role": "user", "content": "继续搭建画布"}],
        job_meta={},
        max_steps=1,
    )
    first_runtime._execute = AsyncMock(  # type: ignore[method-assign]
        return_value=({"message": "画布状态已读取"}, [])
    )

    limited_events = [event async for event in first_runtime.run()]

    assert limited_events[-1]["type"] == "done"
    assert limited_events[-1]["status"] == "limit"
    assert "usage" in limited_events[-1]
    assert {
        "type": "question",
        "question_kind": "continuation",
        "message": "本轮行动次数已用完，是否继续执行剩余步骤？",
        "options": ["继续执行"],
    } in limited_events

    captured_payloads: list[dict] = []

    async def continuation_chat(**kwargs):
        captured_payloads.append(json.loads(kwargs["user"]))
        return (
            ReactDecision(
                action="respond",
                summary="继续检查后完成",
                message="剩余步骤已继续处理。",
            ),
            {"model": "test"},
        )

    monkeypatch.setattr(react_agent, "chat_structured", continuation_chat)
    continuation_runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=2,
        trace_id="trace-continuation",
        product_brief={},
        conversation=[
            {"role": "user", "content": "继续搭建画布"},
            {
                "role": "assistant",
                "content": "本轮行动次数已用完，是否继续执行剩余步骤？",
            },
            {"role": "user", "content": "继续执行"},
        ],
        job_meta={
            "agent_continuation": True,
            "agent_trace": [{"type": "tool.result", "name": "canvas_query", "status": "success"}],
        },
    )

    continuation_events = [event async for event in continuation_runtime.run()]

    assert continuation_events[-1]["type"] == "done"
    assert continuation_events[-1]["status"] == "complete"
    assert "usage" in continuation_events[-1]
    assert captured_payloads[0]["continuation"] is True
    assert "world" in captured_payloads[0]
    assert "previous_trace" not in captured_payloads[0]


async def test_react_runtime_sends_completed_nodes_to_next_decision(monkeypatch):
    node_id = "done_image"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "gen_image",
                "title": "已完成角色图",
                "status": "success",
                "outputUri": "jobs/j1/done.jpg",
                "artifactIds": ["artifact-1"],
            }
        ]
    )
    session = _FakeSession(job)
    payloads: list[dict] = []

    async def fake_chat(**kwargs):
        payloads.append(json.loads(kwargs["user"]))
        return (
            ReactDecision(
                action="respond",
                summary="没有未完成节点",
                message="已完成节点无需重复生成。",
            ),
            {},
        )

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-completed-nodes",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=session,
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "complete"
    assert "usage" in events[-1]
    completed = next(
        item for item in payloads[0]["world"]["nodes"] if item["id"] == node_id
    )
    assert completed["kind"] == "gen_image"
    assert completed["status"] == "success"
    assert completed["has_output"] is True


async def test_react_runtime_deduplicates_unchanged_canvas_queries_without_completing_task(
    monkeypatch,
):
    decision = ReactDecision(
        action="tool",
        summary="查询当前画布",
        tool_name="canvas_query",
        tool_input={},
    )

    async def fake_chat(**_kwargs):
        return decision, {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job(
        [
            {
                "id": "image_1",
                "kind": "gen_image",
                "title": "角色图",
                "status": "success",
                "outputUri": "jobs/j1/character.jpg",
            }
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-query-dedupe",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=_FakeSession(job),
        max_steps=4,
    )

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "complete"
    assert "usage" in events[-1]
    assert any(event.get("status") == "skipped" for event in events)
    assert any(
        event.get("type") == "tool.result"
        and event.get("output", {}).get("has_pending_work") is False
        for event in events
    )


async def test_repeated_query_does_not_stop_when_nodes_are_unfinished(monkeypatch):
    decision = ReactDecision(
        action="tool",
        summary="等待未完成的视频节点",
        tool_name="canvas_query",
        tool_input={},
    )

    async def fake_chat(**_kwargs):
        return decision, {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job(
        [
            {
                "id": "video_1",
                "kind": "gen_video",
                "title": "镜头视频",
                "status": "running",
            }
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-query-pending",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=_FakeSession(job),
        max_steps=4,
    )
    runtime.turn_run_node_ids.add("video_1")

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "waiting"
    assert events[-1]["wait_reason"] == "task"
    assert "usage" in events[-1]
    query_results = [
        event
        for event in events
        if event.get("type") == "tool.result" and event.get("name") == "canvas_query"
    ]
    assert query_results[-1]["output"]["has_pending_work"] is True
    assert query_results[-1]["output"]["pending_node_ids"] == ["video_1"]


async def test_canvas_query_reports_terminal_task_even_if_graph_status_is_stale(
    monkeypatch,
):
    task_id = uuid.uuid4()

    class TaskService:
        def __init__(self, _session):
            pass

        async def list(self, _job_id):
            return [
                SimpleNamespace(
                    id=task_id,
                    node_id="video_1",
                    status="failed",
                    error_message="provider failed",
                    output_json={"retryable": False},
                )
            ]

    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    job = _canvas_job([{"id": "video_1", "kind": "gen_video", "status": "running"}])
    session = _FakeSession(job)
    session.scalars = AsyncMock()
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-terminal-task",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=session,
    )
    runtime.turn_run_node_ids.add("video_1")
    runtime.turn_task_ids.add(str(task_id))

    output, _ = await runtime._execute("canvas_query", {})

    assert output["has_pending_work"] is False
    assert output["pending_node_ids"] == []
    assert output["turn_tasks"] == [
        {
            "task_id": str(task_id),
            "node_id": "video_1",
            "status": "failed",
            "error": "provider failed",
            "retryable": False,
        }
    ]


async def test_terminal_failed_task_allows_agent_to_explain_and_complete(monkeypatch):
    task_id = uuid.uuid4()
    decisions = iter(
        [
            ReactDecision(
                action="tool",
                summary="检查任务终态",
                tool_name="canvas_query",
                tool_input={},
            ),
            ReactDecision(action="respond", message="生成失败：provider failed"),
        ]
    )

    async def fake_chat(**_kwargs):
        return next(decisions), {}

    class TaskService:
        def __init__(self, _session):
            pass

        async def list(self, _job_id):
            return [
                SimpleNamespace(
                    id=task_id,
                    node_id="video_1",
                    status="failed",
                    error_message="provider failed",
                    output_json={"retryable": False},
                )
            ]

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    job = _canvas_job([{"id": "video_1", "kind": "gen_video", "status": "running"}])
    session = _FakeSession(job)
    session.scalars = AsyncMock()
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-terminal-response",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=session,
        max_steps=3,
    )
    runtime.turn_run_node_ids.add("video_1")
    runtime.turn_task_ids.add(str(task_id))

    events = [event async for event in runtime.run()]

    assert any(
        event.get("type") == "message.done" and event.get("message") == "生成失败：provider failed"
        for event in events
    )
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "complete"


async def test_runtime_waits_for_task_state_without_another_llm_decision(monkeypatch):
    task_id = uuid.uuid4()
    statuses = iter(["pending", "success"])

    class TaskService:
        def __init__(self, _session):
            pass

        async def get(self, _job_id, _task_id):
            return SimpleNamespace(status=next(statuses))

    completed_graph = {
        "nodes": [
            {
                "id": "video",
                "kind": "gen_video",
                "status": "success",
                "outputUri": "file:///video.mp4",
            }
        ],
        "edges": [],
        "revision": 4,
    }
    fake_canvas = SimpleNamespace(get_graph=AsyncMock(return_value=completed_graph))
    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="task-wait",
        product_brief={},
        conversation=[],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=object(),
        task_wait_timeout_sec=1,
        task_poll_interval_sec=0.01,
    )

    events = [event async for event in runtime._wait_for_task(str(task_id), "video")]

    assert events[-1]["type"] == "task.done"
    assert events[-1]["status"] == "success"
    assert runtime.turn_completed_node_ids == {"video"}
    assert runtime.job_meta["free_graph"]["revision"] == 4


async def test_cached_task_releases_reserved_agent_media_budget(monkeypatch):
    task_id = uuid.uuid4()

    class TaskService:
        def __init__(self, _session):
            pass

        async def get(self, _job_id, _task_id):
            return SimpleNamespace(status="cached", started_at=None)

    graph = {"nodes": [], "edges": [], "revision": 2}
    fake_canvas = SimpleNamespace(get_graph=AsyncMock(return_value=graph))
    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="cached-budget",
        product_brief={},
        conversation=[],
        job_meta={"free_graph": graph},
        session=object(),
    )
    runtime._track_media_charge(str(task_id), outputs=2, known_cost_cny=3.5, cost_unknown=True)

    events = [event async for event in runtime._wait_for_task(str(task_id), "image")]

    assert runtime.media_runs_started == 0
    assert runtime.media_task_count == 0
    assert runtime.known_media_cost_cny == 0.0
    assert runtime.media_cost_unknown is False
    assert events[-1]["media_budget"]["outputs_started"] == 0
    assert events[-1]["media_budget"]["known_cost_cny"] == 0.0


async def test_successful_task_replaces_estimate_with_actual_agent_media_cost(monkeypatch):
    task_id = uuid.uuid4()

    class TaskService:
        def __init__(self, _session):
            pass

        async def get(self, _job_id, _task_id):
            return SimpleNamespace(
                status="success",
                started_at=datetime.now(UTC),
                output_json={"provider_invoked": True, "cost_cny": 1.25},
            )

    graph = {"nodes": [], "edges": [], "revision": 2}
    fake_canvas = SimpleNamespace(get_graph=AsyncMock(return_value=graph))
    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="actual-budget",
        product_brief={},
        conversation=[],
        job_meta={"free_graph": graph},
        session=object(),
    )
    runtime._track_media_charge(
        str(task_id), outputs=2, known_cost_cny=3.5, cost_unknown=False
    )

    events = [event async for event in runtime._wait_for_task(str(task_id), "image")]

    assert runtime.known_media_cost_cny == 1.25
    assert runtime.media_ledger.estimated_cost_cny == 3.5
    assert runtime.media_ledger.settled_cost_cny == 1.25
    assert events[-1]["media_budget"]["known_cost_cny"] == 1.25
    assert events[-1]["media_budget"]["estimated_cost_cny"] == 3.5
    assert events[-1]["media_budget"]["settled_cost_cny"] == 1.25


async def test_canvas_query_fingerprint_keeps_node_scope_distinct():
    job = _canvas_job(
        [
            {"id": "image_1", "kind": "gen_image", "title": "第一张"},
            {"id": "image_2", "kind": "gen_image", "title": "第二张"},
        ]
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-query-node-scope",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    first, _ = await runtime._execute("canvas_query", {"node_id": "image_1"})
    second, _ = await runtime._execute("canvas_query", {"node_id": "image_2"})

    assert first.get("skipped") is not True
    assert second.get("skipped") is not True
    assert first["node"]["id"] == "image_1"
    assert second["node"]["id"] == "image_2"


async def test_mutation_resets_canvas_query_deduplication(monkeypatch):
    decisions = iter(
        [
            ReactDecision(
                action="tool",
                summary="读取画布",
                tool_name="canvas_query",
                tool_input={},
            ),
            ReactDecision(
                action="tool",
                summary="添加节点",
                tool_name="canvas_add_node",
                tool_input={"kind": "text", "content": "新的文本"},
            ),
            ReactDecision(
                action="tool",
                summary="重新读取变化后的画布",
                tool_name="canvas_query",
                tool_input={},
            ),
            ReactDecision(
                action="respond",
                summary="完成",
                message="画布已更新。",
            ),
        ]
    )

    async def fake_chat(**_kwargs):
        return next(decisions), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-query-reset",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    events = [event async for event in runtime.run()]
    query_results = [
        event
        for event in events
        if event.get("type") == "tool.result" and event.get("name") == "canvas_query"
    ]

    assert len(query_results) == 2
    assert all(event.get("status") == "success" for event in query_results)
    assert len(query_results[-1]["output"]["nodes"]) == 1


async def test_react_runtime_skips_successful_node_without_running_generator(monkeypatch):
    node_id = "already_done"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "gen_image",
                "status": "success",
                "outputUri": "jobs/j1/already_done.jpg",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-idempotent-node",
        product_brief={},
        conversation=[],
        job_meta=job.meta,
        session=session,
    )
    execute = _mock_node_execution(monkeypatch, {})

    output, artifacts = await runtime._run_canvas_node(CanvasService(session), node_id)

    assert output["skipped"] is True
    assert output["message"] == "节点已完成，已跳过重复执行"
    assert artifacts == []
    execute.assert_not_awaited()


async def test_react_runtime_stops_repeated_mutations_without_progress(monkeypatch):
    decision = ReactDecision(
        action="tool",
        summary="重复添加",
        tool_name="canvas_add_node",
        tool_input={"kind": "text", "content": "重复内容"},
    )

    async def fake_chat(**_kwargs):
        return decision, {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-loop-guard",
        product_brief={},
        conversation=[],
        job_meta={},
        max_steps=32,
    )
    runtime._execute = AsyncMock(return_value=({"message": "无变化"}, []))  # type: ignore[method-assign]

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "complete"
    assert "usage" in events[-1]
    assert sum(event.get("type") == "tool.call" for event in events) == 4
    assert any("没有带来新的画布变化" in str(event.get("message") or "") for event in events)


async def test_react_runtime_does_not_count_repeated_queries_as_loop(monkeypatch):
    decision = ReactDecision(
        action="tool",
        summary="查询画布",
        tool_name="canvas_query",
        tool_input={},
    )

    async def fake_chat(**_kwargs):
        return decision, {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-query-observation",
        product_brief={},
        conversation=[],
        job_meta={},
        max_steps=4,
    )
    runtime._execute = AsyncMock(
        return_value=({"message": "画布状态", "nodes": [], "edges": []}, [])
    )  # type: ignore[method-assign]

    events = [event async for event in runtime.run()]

    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "limit"
    assert "usage" in events[-1]
    assert not any("没有带来新的画布变化" in str(event.get("message") or "") for event in events)


async def test_canvas_run_node_writes_media_back_to_agent_node(monkeypatch):
    node_id = "agent_image_1"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "gen_image",
                "title": "产品关键帧",
                "x": 120,
                "y": 80,
                "prompt": "产品放在木桌上",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-test",
        product_brief={},
        conversation=[],
        job_meta={},
        session=session,
    )
    _mock_node_execution(
        monkeypatch,
        {
            "ok": True,
            "node_id": node_id,
            "kind": "gen_image",
            "image": {
                "local_uri": "jobs/j1/keyframe.jpg",
                "remote_url": "https://cdn.example/keyframe.jpg",
            },
            "message": "生图完成",
            "artifacts": [],
        },
    )
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 0}
    )
    runtime._media_budget_rejection = AsyncMock(return_value=None)  # type: ignore[method-assign]

    graph, _artifacts = await runtime._run_canvas_node(CanvasService(session), node_id)

    assert [node["id"] for node in graph["nodes"]] == [node_id]
    updated = graph["nodes"][0]
    assert updated["title"] == "产品关键帧"
    assert graph["status"] == "pending"
    assert graph["task_id"]
    assert updated.get("outputUri") is None


async def test_canvas_run_node_accepts_text_nodes(monkeypatch):
    node_id = "agent_text_1"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "text",
                "title": "视频文案",
                "x": 120,
                "y": 80,
                "prompt": "镜头缓慢推进，突出产品细节。",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-text",
        product_brief={},
        conversation=[],
        job_meta={},
        session=session,
    )
    _mock_node_execution(
        monkeypatch,
        {
            "ok": True,
            "node_id": node_id,
            "kind": "text",
            "text": "镜头缓慢推进，突出产品细节。",
            "message": "文本已就绪（15 字）",
            "artifacts": [],
        },
    )

    graph, artifacts = await runtime._run_canvas_node(CanvasService(session), node_id)

    assert artifacts == []
    assert [node["id"] for node in graph["nodes"]] == [node_id]
    updated = graph["nodes"][0]
    assert updated["kind"] == "text"
    assert graph["status"] == "pending"
    assert updated.get("status") != "success"
    assert updated["prompt"] == "镜头缓慢推进，突出产品细节。"


async def test_text_node_uses_content_instead_of_breakdown_prompt(monkeypatch):
    node_id = "agent_breakdown_text"
    breakdown = "场景一：老人坐在木屋中。\n场景二：老人起身走向窗边。"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "text",
                "title": "剧本拆解结果",
                "prompt": "请将剧本拆解为场景、动作和对白",
                "content": breakdown,
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-breakdown-content",
        product_brief={},
        conversation=[],
        job_meta={},
        session=session,
    )
    execute_mock = _mock_node_execution(
        monkeypatch,
        {
            "ok": True,
            "node_id": node_id,
            "kind": "text",
            "text": breakdown,
            "message": f"文本已就绪（{len(breakdown)} 字）",
            "artifacts": [],
        },
    )

    graph, _artifacts = await runtime._run_canvas_node(CanvasService(session), node_id)

    execute_mock.assert_awaited_once()
    assert execute_mock.await_args.args[1].content == breakdown
    updated = graph["nodes"][0]
    assert updated["prompt"] == "请将剧本拆解为场景、动作和对白"
    assert updated["content"] == breakdown


async def test_agent_style_is_optional_when_running_image_node(monkeypatch):
    node_id = "agent_image_style_gate"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "gen_image",
                "title": "产品关键帧",
                "prompt": "产品放在木桌上",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-style-gate",
        product_brief={},
        conversation=[{"role": "user", "content": "生成产品关键帧"}],
        job_meta=job.meta,
        session=session,
    )
    decisions = iter(
        [
            ReactDecision(
                action="tool",
                summary="执行生图节点",
                tool_name="canvas_run_node",
                tool_input={"node_id": node_id},
            ),
            ReactDecision(
                action="respond",
                summary="生成完成",
                message="图片已生成。",
            ),
        ]
    )

    async def fake_chat_structured(**_kwargs):
        return next(decisions), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat_structured)
    runtime._execute = AsyncMock(  # type: ignore[method-assign]
        return_value=(
            {
                "message": "图片已生成",
                "nodes": job.meta["free_graph"]["nodes"],
                "edges": [],
            },
            [],
        )
    )

    events = [event async for event in runtime.run()]

    assert any(event.get("type") == "trace" and event.get("stage") == "style" for event in events)
    assert any(event.get("type") == "tool.call" for event in events)
    assert not any(event.get("type") == "question" for event in events)
    assert job.meta["free_graph"].get("styleLock") is None


async def test_style_confirmation_is_scoped_to_target_node():
    node_id = "agent_image_style_confirmed"
    job = _canvas_job(
        [
            {
                "id": node_id,
                "kind": "gen_image",
                "title": "产品关键帧",
                "prompt": "产品放在木桌上",
            }
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-style-confirmed",
        product_brief={},
        conversation=[{"role": "user", "content": "使用写实电影感"}],
        job_meta=job.meta,
        session=session,
    )

    assert await runtime._ensure_style_lock(node_id) is None
    graph = job.meta["free_graph"]
    assert graph.get("styleLock") is None
    assert "写实" in graph["nodes"][0]["styleLock"]


async def test_explicit_project_wide_style_is_persisted_to_graph():
    node_id = "agent_image_global_style"
    job = _canvas_job([{"id": node_id, "kind": "gen_image", "prompt": "产品图"}])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-global-style",
        product_brief={},
        conversation=[{"role": "user", "content": "整个项目统一使用写实电影感"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )

    assert await runtime._ensure_style_lock(node_id) is None
    assert "写实" in job.meta["free_graph"]["styleLock"]


async def test_unrelated_character_nodes_are_not_connected_to_video(monkeypatch):
    video_id = "agent_video_two_roles"
    job = _canvas_job(
        [
            {
                "id": "role_xiaomi",
                "kind": "gen_image",
                "title": "角色设定图 | 小米",
                "prompt": "角色小米，服务器机房，正面全身",
                "remoteUrl": "https://cdn.example/xiaomi.jpg",
            },
            {
                "id": "role_ajie",
                "kind": "gen_image",
                "title": "角色设定图 | 阿杰",
                "prompt": "角色阿杰，服务器机房，正面全身",
                "remoteUrl": "https://cdn.example/ajie.jpg",
            },
            {
                "id": video_id,
                "kind": "gen_video",
                "title": "分镜视频",
                "prompt": "小米和阿杰在机房交谈，两个人同框",
            },
        ]
    )
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="trace-two-roles",
        product_brief={"style_lock": "写实电影感"},
        conversation=[],
        job_meta={},
        session=session,
    )
    execute = _mock_node_execution(
        monkeypatch,
        {
            "ok": True,
            "node_id": video_id,
            "kind": "gen_video",
            "clips": [
                {
                    "local_uri": "jobs/j1/two_roles.mp4",
                    "remote_url": "https://cdn.example/video.mp4",
                }
            ],
            "message": "视频完成",
            "artifacts": [],
        },
    )
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 0}
    )
    runtime._media_budget_rejection = AsyncMock(return_value=None)  # type: ignore[method-assign]

    output, _ = await runtime._run_canvas_node(CanvasService(session), video_id)

    assert output["edges"] == []
    request = execute.await_args.args[1]
    assert request.parent_uris == []
    assert request.required_reference_count == 0


async def test_destructive_canvas_tools_require_user_confirmation(monkeypatch):
    graph = {
        "nodes": [{"id": "voice", "kind": "tts", "title": "配音"}],
        "edges": [],
        "revision": 3,
    }
    fake_canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        delete_node=AsyncMock(return_value={"nodes": [], "edges": [], "revision": 4}),
    )
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)

    unconfirmed = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="delete-unconfirmed",
        product_brief={},
        conversation=[{"role": "user", "content": "删掉配音节点"}],
        job_meta={"free_graph": graph},
        session=object(),
    )
    rejected, _ = await unconfirmed._execute("canvas_delete_node", {"node_id": "voice"})

    assert rejected["error"] == "canvas_delete_confirmation_required"
    fake_canvas.delete_node.assert_not_awaited()

    confirmed = ReactAgentRuntime(
        job_id=unconfirmed.job_id,
        version=1,
        trace_id="delete-confirmed",
        product_brief={},
        conversation=[{"role": "user", "content": "确认删除节点"}],
        job_meta={
            "free_graph": graph,
            "agent_pending_approval": rejected["approval"],
        },
        session=object(),
    )
    deleted, _ = await confirmed._execute("canvas_delete_node", {"node_id": "voice"})

    assert deleted["nodes"] == []
    assert deleted["approval_consumed"] == rejected["approval"]["id"]
    fake_canvas.delete_node.assert_awaited_once_with(
        confirmed.job_id,
        "voice",
        created_by_user_id=None,
    )

    replayed, _ = await confirmed._execute("canvas_delete_node", {"node_id": "voice"})
    assert replayed["error"] == "canvas_delete_confirmation_required"
    assert replayed["approval"]["id"] != rejected["approval"]["id"]
    assert fake_canvas.delete_node.await_count == 1


async def test_nonempty_canvas_reset_and_version_restore_are_guarded(monkeypatch):
    graph = {
        "nodes": [{"id": "copy", "kind": "text", "content": "保留"}],
        "edges": [],
        "revision": 7,
    }
    fake_canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        replace_graph=AsyncMock(),
        restore_version=AsyncMock(return_value={"nodes": [], "edges": [], "revision": 8}),
    )
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="destructive-guard",
        product_brief={},
        conversation=[{"role": "user", "content": "重新整理画布"}],
        job_meta={"free_graph": graph},
        session=object(),
    )

    reset, _ = await runtime._execute("canvas_init", {"nodes": [], "edges": []})
    restore, _ = await runtime._execute("canvas_restore_version", {"version": 2})

    assert reset["error"] == "canvas_reset_confirmation_required"
    assert restore["error"] == "canvas_restore_confirmation_required"
    fake_canvas.replace_graph.assert_not_awaited()
    fake_canvas.restore_version.assert_not_awaited()


async def test_generated_images_return_to_the_model_as_visual_inputs(monkeypatch):
    node = {
        "id": "result-image",
        "kind": "gen_image",
        "title": "产品关键帧",
        "status": "success",
        "outputUri": "file:///jobs/result.png",
        "previewKind": "image",
    }
    graph = {"nodes": [node], "edges": []}
    fake_canvas = SimpleNamespace(get_graph=AsyncMock(return_value=graph))
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)

    async def resolve_visual(uri, **_kwargs):
        if uri.startswith("file://"):
            return "data:image/png;base64,cHJpdmF0ZQ=="
        return uri

    monkeypatch.setattr(react_agent, "provider_image_input", resolve_visual)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="visual-review",
        product_brief={"assets": {"images": ["https://cdn.example/reference.png"]}},
        conversation=[],
        job_meta={"free_graph": graph},
        session=object(),
        request_base="https://app.example/",
    )

    inspected, _ = await runtime._execute("canvas_inspect_media", {"node_id": "result-image"})
    visual_inputs = await runtime._visual_inputs()

    assert inspected["inspection"]["vision_available"] is True
    assert "url" not in inspected["inspection"]["visual_input"]
    assert visual_inputs[0]["source_id"] == "result-image"
    assert visual_inputs[0]["url"].startswith("data:image/png;base64,")
    assert "https://cdn.example/reference.png" in await runtime._project_image_urls()


async def test_visual_payload_budget_does_not_cache_rejected_data_urls(monkeypatch):
    images = [f"file:///private-{index}.png" for index in range(3)]
    resolved: list[str] = []

    async def resolve_visual(uri, **_kwargs):
        resolved.append(uri)
        return f"data:image/png;base64,{uri[-5:]}" + ("x" * 20)

    monkeypatch.setattr(react_agent, "provider_image_input", resolve_visual)
    monkeypatch.setattr(react_agent, "MAX_PROVIDER_VISUAL_PAYLOAD_CHARS", 50)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="bounded-visual-cache",
        product_brief={"assets": {"images": images}},
        conversation=[],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=object(),
    )

    visual_inputs = await runtime._visual_inputs()

    assert len(visual_inputs) == 1
    assert len(runtime._visual_input_cache) == 1
    assert len(runtime.visual_input_warnings) == 1
    assert resolved == images[:2]


async def test_visual_bytes_stay_out_of_model_text_and_audit_trace(monkeypatch):
    captured: dict[str, object] = {}

    async def resolve_visual(_uri, **_kwargs):
        return "data:image/png;base64,cHJpdmF0ZS1ieXRlcw=="

    async def fake_chat_structured(**kwargs):
        captured.update(kwargs)
        return ReactDecision(action="respond", message="已完成图片分析。"), {}

    monkeypatch.setattr(react_agent, "provider_image_input", resolve_visual)
    monkeypatch.setattr(react_agent, "chat_structured", fake_chat_structured)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="visual-descriptor-audit",
        product_brief={},
        conversation=[{"role": "user", "content": "请分析这张参考图"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
        session=object(),
        turn_assets=[
            {
                "uri": "file:///reference.png",
                "name": "reference.png",
                "mime_type": "image/png",
                "kind": "image",
            }
        ],
        execution_mode="analyze",
    )

    events = [event async for event in runtime.run()]

    assert captured["image_urls"] == ["data:image/png;base64,cHJpdmF0ZS1ieXRlcw=="]
    assert "data:image" not in str(captured["user"])
    assert "user_explicit_attachment" in str(captured["user"])
    visual_trace = next(
        event
        for event in events
        if event.get("type") == "trace"
        and event.get("stage") == "visual_input"
        and event.get("status") == "success"
    )
    assert "data:image" not in str(visual_trace)
    assert visual_trace["output"]["visual_inputs"][0]["selection_reason"] == (
        "user_explicit_attachment"
    )


@pytest.mark.parametrize(
    "text",
    [
        "不确认删除节点",
        "我还没有确认",
        "不同意",
        "不批准",
        "reject",
        "cancel",
    ],
)
async def test_negated_free_text_never_consumes_destructive_approval(monkeypatch, text):
    graph = {
        "nodes": [{"id": "voice", "kind": "tts", "title": "配音"}],
        "edges": [],
        "revision": 3,
    }
    fake_canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        delete_node=AsyncMock(),
    )
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    issuer = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="approval-negation-issuer",
        product_brief={},
        conversation=[{"role": "user", "content": "删除配音节点"}],
        job_meta={"free_graph": graph},
        session=object(),
    )
    rejected, _ = await issuer._execute("canvas_delete_node", {"node_id": "voice"})
    runtime = ReactAgentRuntime(
        job_id=issuer.job_id,
        version=1,
        trace_id="approval-negation",
        product_brief={},
        conversation=[{"role": "user", "content": text}],
        job_meta={
            "free_graph": graph,
            "agent_pending_approval": rejected["approval"],
        },
        session=object(),
    )

    output, _ = await runtime._execute("canvas_delete_node", {"node_id": "voice"})

    assert output["error"] == "canvas_delete_confirmation_required"
    fake_canvas.delete_node.assert_not_awaited()


async def test_structured_approval_must_match_pending_id(monkeypatch):
    graph = {
        "nodes": [{"id": "voice", "kind": "tts", "title": "配音"}],
        "edges": [],
        "revision": 3,
    }
    fake_canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        delete_node=AsyncMock(return_value={"nodes": [], "edges": [], "revision": 4}),
    )
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    issuer = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="structured-approval-issuer",
        product_brief={},
        conversation=[{"role": "user", "content": "删除配音节点"}],
        job_meta={"free_graph": graph},
        session=object(),
    )
    requested, _ = await issuer._execute("canvas_delete_node", {"node_id": "voice"})
    pending = requested["approval"]

    wrong = ReactAgentRuntime(
        job_id=issuer.job_id,
        version=1,
        trace_id="structured-approval-wrong",
        product_brief={},
        conversation=[{"role": "user", "content": "批准执行"}],
        job_meta={"free_graph": graph, "agent_pending_approval": pending},
        session=object(),
        approval_response={"approval_id": "wrong", "decision": "approve"},
    )
    wrong_output, _ = await wrong._execute("canvas_delete_node", {"node_id": "voice"})
    assert wrong_output["error"] == "canvas_delete_confirmation_required"

    approved = ReactAgentRuntime(
        job_id=issuer.job_id,
        version=1,
        trace_id="structured-approval-correct",
        product_brief={},
        conversation=[{"role": "user", "content": "批准执行"}],
        job_meta={"free_graph": graph, "agent_pending_approval": pending},
        session=object(),
        approval_response={"approval_id": pending["id"], "decision": "approve"},
    )
    result, _ = await approved._execute("canvas_delete_node", {"node_id": "voice"})
    assert result["approval_consumed"] == pending["id"]
    assert fake_canvas.delete_node.await_count == 1


async def test_persistent_approval_is_consumed_before_target_commit(monkeypatch):
    project_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    run_id = uuid.uuid4()
    source_message_id = uuid.uuid4()
    graph = {
        "nodes": [{"id": "voice", "kind": "tts", "title": "配音"}],
        "edges": [],
        "revision": 3,
    }
    issuer = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="persistent-approval-issuer",
        product_brief={},
        conversation=[{"role": "user", "content": "删除配音节点"}],
        job_meta={"free_graph": graph},
        session=object(),
    )
    pending = issuer._issue_approval(graph, operation="delete_node", target="voice")
    approval_row = SimpleNamespace(
        id=pending["id"],
        status="pending",
        project_id=project_id,
        conversation_id=conversation_id,
        operation="delete_node",
        target="voice",
        canvas_revision=3,
        fingerprint=pending["fingerprint"],
        expires_at=datetime.fromtimestamp(pending["expires_at"], tz=UTC),
        decision=None,
        decided_by_user_id=None,
        consumed_by_run_id=None,
        decided_at=None,
        consumed_at=None,
    )
    source_message = SimpleNamespace(meta={"pending_approval": dict(pending)})
    session = SimpleNamespace(
        scalar=AsyncMock(return_value=approval_row),
        get=AsyncMock(return_value=source_message),
    )

    async def delete_node(*_args, **_kwargs):
        assert approval_row.status == "consumed"
        assert approval_row.consumed_by_run_id == run_id
        return {"nodes": [], "edges": [], "revision": 4}

    fake_canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        delete_node=AsyncMock(side_effect=delete_node),
    )
    monkeypatch.setattr("boombuble.orchestrator.canvas.CanvasService", lambda _session: fake_canvas)
    runtime = ReactAgentRuntime(
        job_id=issuer.job_id,
        version=1,
        trace_id="persistent-approval-consumer",
        product_brief={},
        conversation=[{"role": "user", "content": "批准执行"}],
        job_meta={"free_graph": graph, "agent_pending_approval": pending},
        session=session,
        actor_user_id=uuid.uuid4(),
        agent_run_id=run_id,
        execution_mode="execute",
        approval_response={"approval_id": pending["id"], "decision": "approve"},
        approval_source_message_id=source_message_id,
        approval_project_id=project_id,
        approval_conversation_id=conversation_id,
        persistent_approvals=True,
    )

    result, _ = await runtime._execute("canvas_delete_node", {"node_id": "voice"})

    assert result["approval_consumed"] == pending["id"]
    assert source_message.meta["pending_approval"] is None


@pytest.mark.parametrize("execution_mode", ["analyze", "draft"])
async def test_execution_mode_blocks_model_selected_mutation(execution_mode):
    job = _canvas_job([])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id=f"mode-{execution_mode}",
        product_brief={},
        conversation=[{"role": "user", "content": "不要生成图片，只分析"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode=execution_mode,
        turn_assets=[
            {
                "uri": "file:///reference.png",
                "name": "reference.png",
                "mime_type": "image/png",
                "kind": "image",
            }
        ],
    )

    output, _ = await runtime._execute(
        "canvas_add_node", {"kind": "gen_image", "prompt": "不应执行"}
    )

    assert output["error"] == "agent_execution_mode_forbidden"
    assert runtime.turn_goal["requires_mutation"] is False
    assert job.meta["free_graph"]["nodes"] == []


@pytest.mark.parametrize("execution_mode", ["analyze", "draft"])
async def test_execution_mode_blocks_style_side_effect_before_run_tool(monkeypatch, execution_mode):
    node_id = "image-without-style"
    job = _canvas_job([{"id": node_id, "kind": "gen_image", "prompt": "产品图"}])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id=f"style-mode-{execution_mode}",
        product_brief={},
        conversation=[{"role": "user", "content": "只分析这个节点"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        execution_mode=execution_mode,
    )
    decisions = iter(
        [
            ReactDecision(
                action="tool",
                summary="尝试运行",
                tool_name="canvas_run_node",
                tool_input={"node_id": node_id},
            ),
            ReactDecision(action="respond", summary="说明", message="仅分析完成。"),
        ]
    )

    async def fake_chat_structured(**_kwargs):
        return next(decisions), {}

    monkeypatch.setattr(react_agent, "chat_structured", fake_chat_structured)
    runtime._ensure_style_lock = AsyncMock()  # type: ignore[method-assign]

    events = [event async for event in runtime.run()]

    runtime._ensure_style_lock.assert_not_awaited()
    assert any(
        event.get("type") == "tool.result"
        and event.get("output", {}).get("error") == "agent_execution_mode_forbidden"
        for event in events
    )
    assert "styleLock" not in job.meta["free_graph"]["nodes"][0]


async def test_media_budget_caps_calls_and_requires_high_cost_confirmation(monkeypatch):
    node_id = "expensive-video"
    node = {
        "id": node_id,
        "kind": "gen_video",
        "title": "成片",
        "prompt": "产品展示",
        "durationSec": 10,
    }
    job = _canvas_job([node])
    session = _FakeSession(job)
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="media-budget",
        product_brief={},
        conversation=[{"role": "user", "content": "生成视频"}],
        job_meta=job.meta,
        session=session,
        max_media_runs=1,
        cost_confirmation_cny=5,
    )
    enqueue = _mock_node_execution(monkeypatch, {})
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "known_cost_cny": 6.0,
            "unknown_cost_nodes": 0,
            "cost_cny": 6.0,
        }
    )

    approval, _ = await runtime._run_canvas_node(CanvasService(session), node_id)

    assert approval["error"] == "cost_approval_required"
    enqueue.assert_not_awaited()

    runtime.conversation = [{"role": "user", "content": "确认并继续生成"}]
    started, _ = await runtime._run_canvas_node(CanvasService(session), node_id)
    capped, _ = await runtime._run_canvas_node(CanvasService(session), node_id)

    assert started["status"] == "pending"
    assert started["media_budget"]["runs_started"] == 1
    assert capped["error"] == "media_budget_exhausted"
    assert enqueue.await_count == 1


async def test_first_low_cost_media_run_requires_explicit_confirmation(monkeypatch):
    node_id = "low-cost-image"
    node = {"id": node_id, "kind": "gen_image", "prompt": "产品图"}
    job = _canvas_job([node])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="low-cost-media-approval",
        product_brief={},
        conversation=[{"role": "user", "content": "生成产品图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        cost_confirmation_cny=5,
    )
    enqueue = _mock_node_execution(monkeypatch, {})
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.2, "unknown_cost_nodes": 0}
    )

    rejected, _ = await runtime._run_canvas_node(CanvasService(runtime.session), node_id)

    assert rejected["error"] == "cost_approval_required"
    assert rejected["approval"]["operation"] == "media_cost"
    enqueue.assert_not_awaited()


async def test_first_unknown_cost_media_run_requires_bound_confirmation():
    node = {"id": "unknown-price", "kind": "gen_image", "prompt": "产品图"}
    job = _canvas_job([node])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="unknown-cost",
        product_brief={},
        conversation=[{"role": "user", "content": "生成产品图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 1}
    )

    rejected = await runtime._media_budget_rejection(job.meta["free_graph"], node)

    assert rejected is not None
    assert rejected["error"] == "cost_approval_required"
    assert rejected["approval"]["operation"] == "media_cost"
    assert rejected["approval"]["target"] == "unknown-price"
    assert rejected["approval"]["max_cost_cny"] is None


async def test_unknown_cost_accepts_explicit_natural_language_confirmation():
    node = {"id": "unknown-price", "kind": "gen_image", "prompt": "产品图"}
    job = _canvas_job([node])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="unknown-cost-confirmed",
        product_brief={},
        conversation=[{"role": "user", "content": "生成产品图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
    )
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 1}
    )

    rejected = await runtime._media_budget_rejection(job.meta["free_graph"], node)
    assert rejected is not None

    runtime.conversation = [{"role": "user", "content": "已经确定了"}]
    runtime.pending_approval = rejected["approval"]
    approved = await runtime._media_budget_rejection(job.meta["free_graph"], node)

    assert approved == {"approval_consumed": rejected["approval"]["id"]}


async def test_unlimited_cost_mode_skips_media_limits_estimates_and_confirmation():
    node = {"id": "unlimited-image", "kind": "gen_image", "variantCount": 8}
    job = _canvas_job([node])
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="unlimited-media-cost",
        product_brief={},
        conversation=[{"role": "user", "content": "生成产品图"}],
        job_meta=job.meta,
        session=_FakeSession(job),
        cost_mode="unlimited",
        max_media_runs=1,
    )
    runtime.media_runs_started = 20
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        side_effect=AssertionError("unlimited mode must not estimate media cost")
    )

    rejection = await runtime._media_budget_rejection(job.meta["free_graph"], node)
    llm_events = await runtime._llm_cost_gate_events(context_chars=100_000)

    assert rejection is None
    assert llm_events == []
    assert runtime.pending_approval is None


def test_agent_image_parameters_fail_fast_against_model_catalog():
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="image-constraint",
        product_brief={},
        conversation=[],
        job_meta={},
    )

    constraint = runtime._image_node_constraint(
        {
            "id": "image",
            "kind": "gen_image",
            "model": "gpt-image-2",
            "modelProvider": "apimart",
            "aspectRatio": "7:5",
            "imageSize": "8k",
        },
        graph={"nodes": [], "edges": []},
    )

    assert constraint is not None
    assert constraint["error"] == "image_model_constraint"
    assert "比例仅支持" in constraint["message"]


async def test_runtime_surfaces_server_approval_as_a_deterministic_question(monkeypatch):
    decision = ReactDecision(
        action="tool",
        summary="准备生成视频",
        tool_name="canvas_run_node",
        tool_input={"node_id": "video"},
    )
    chat = AsyncMock(return_value=(decision, {}))
    monkeypatch.setattr(react_agent, "chat_structured", chat)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="approval-question",
        product_brief={},
        conversation=[{"role": "user", "content": "生成视频"}],
        job_meta={"free_graph": {"nodes": [], "edges": []}},
    )
    runtime._execute = AsyncMock(  # type: ignore[method-assign]
        return_value=(
            {
                "ok": False,
                "error": "cost_approval_required",
                "message": "需要确认",
                "confirmation_prompt": "预计费用约 ¥8.00，请确认后继续。",
                "confirmation_options": ["确认并继续生成", "调整方案"],
                "nodes": [],
                "edges": [],
            },
            [],
        )
    )

    events = [event async for event in runtime.run()]

    assert {
        "type": "question",
        "question_kind": "approval",
        "message": "预计费用约 ¥8.00，请确认后继续。",
        "options": ["确认并继续生成", "调整方案"],
    } in events
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "waiting"
    assert "usage" in events[-1]
    assert chat.await_count == 1
