import json
from types import SimpleNamespace

from boombuble.agents.coordinator_context import (
    bounded_conversation,
    bounded_interpretation_conversation,
    compact_tool_result,
    recent_tool_observations,
)
from boombuble.agents.react_agent import ReactAgentRuntime, _tool_contracts
from boombuble.agents.world_state import project_world_state


def test_tool_contract_exposes_nested_types_and_usage_description():
    contracts = _tool_contracts()
    patch = contracts["canvas_patch"]

    assert patch["description"]
    assert patch["schema"]["properties"]["create_nodes"] == "CanvasAddNodeInput[]"
    add = contracts["canvas_add_node"]["schema"]["properties"]
    assert add["kind"].startswith("enum<")
    assert add["duration_sec"] == "integer?"


def test_recent_observations_keep_repair_evidence_without_graph_or_media_payloads():
    result = compact_tool_result(
        {
            "ok": False,
            "error": "node_not_found",
            "message": "节点 fake 不存在",
            "requested_node_id": "fake",
            "available_nodes": [
                {"node_id": "real", "kind": "gen_image", "title": "主图", "status": "idle"}
            ],
            "nodes": [{"id": "real", "prompt": "private prompt"}],
            "outputUri": "file:///private/result.png",
        }
    )
    observations = recent_tool_observations(
        [{"tool": "canvas_run_node", "ok": False, "result": result}]
    )

    assert observations[0]["result"]["error"] == "node_not_found"
    assert observations[0]["result"]["available_nodes"][0]["node_id"] == "real"
    assert "nodes" not in observations[0]["result"]
    assert "outputUri" not in observations[0]["result"]


def test_coordinator_payload_includes_bounded_dialogue_and_tool_feedback():
    runtime = ReactAgentRuntime(
        job_id=SimpleNamespace(hex="job"),
        version=1,
        trace_id="trace-context",
        product_brief={},
        conversation=[
            {"role": "user", "content": "把主图改成横版"},
            {"role": "assistant", "content": "你指的是现有主图吗？"},
            {"role": "user", "content": "对"},
        ],
        job_meta={"free_graph": {"nodes": [], "edges": [], "revision": 0}},
        session=SimpleNamespace(),
        llm_client=SimpleNamespace(provider="test", supports_multimodal=False),
    )
    runtime.observations.append(
        {
            "tool": "canvas_update_node",
            "ok": False,
            "result": {"ok": False, "error": "node_not_found", "message": "节点不存在"},
        }
    )

    payload = runtime._coordinator_payload(
        world={"nodes": [], "tasks": []},
        diff={"changed": False},
        visual_inputs=[],
        step=2,
    )

    assert payload["recent_dialogue"][-1] == {"role": "user", "content": "对"}
    assert payload["recent_observations"][-1]["result"]["error"] == "node_not_found"
    assert "schema" in payload["allowed_commands"]["canvas_update_node"]
    assert "schema" not in payload["allowed_commands"]["canvas_add_node"]
    assert len(json.dumps(payload["recent_dialogue"], ensure_ascii=False)) < 7000


def test_coordinator_exposes_only_goal_relevant_destructive_tools():
    runtime = ReactAgentRuntime(
        job_id=SimpleNamespace(hex="job"),
        version=1,
        trace_id="trace-tools",
        product_brief={},
        conversation=[{"role": "user", "content": "删除旧配音节点"}],
        job_meta={"free_graph": {"nodes": [], "edges": [], "revision": 0}},
        session=SimpleNamespace(),
        llm_client=SimpleNamespace(provider="test", supports_multimodal=False),
    )

    allowed = runtime._coordinator_allowed_tools()

    assert "canvas_delete_node" in allowed
    assert "canvas_disconnect" not in allowed
    assert "canvas_restore_version" not in allowed
    assert "canvas_init" not in allowed


def test_coordinator_keeps_creation_toolset_small_and_goal_specific():
    runtime = ReactAgentRuntime(
        job_id=SimpleNamespace(hex="job"),
        version=1,
        trace_id="trace-create-tools",
        product_brief={},
        conversation=[{"role": "user", "content": "生成一张 1:1 产品图"}],
        job_meta={"free_graph": {"nodes": [], "edges": [], "revision": 0}},
        session=SimpleNamespace(),
        llm_client=SimpleNamespace(provider="test", supports_multimodal=False),
    )

    allowed = runtime._coordinator_allowed_tools()

    assert allowed == frozenset({"canvas_patch", "canvas_add_node", "canvas_run_node"})


def test_world_state_exposes_structured_task_diagnostics():
    task = SimpleNamespace(
        id="task-1",
        node_id="image-1",
        status="failed",
        error_message="provider rejected request",
        output_json={
            "error_code": "invalid_request",
            "error_category": "parameter",
            "user_message": "请修改节点参数后重试。",
            "retryable": False,
        },
    )

    world = project_world_state(graph={"nodes": [], "edges": []}, tasks=[task])

    assert world["tasks"][0]["error_code"] == "invalid_request"
    assert world["tasks"][0]["error_category"] == "parameter"
    assert world["tasks"][0]["user_message"] == "请修改节点参数后重试。"


def test_bounded_conversation_keeps_latest_turns():
    messages = [{"role": "user", "content": f"要求 {index} " + "x" * 900} for index in range(12)]

    selected = bounded_conversation(messages, char_budget=2200)

    assert selected[-1]["content"].startswith("要求 11")
    assert sum(len(item["content"]) for item in selected) <= 2200


def test_interpretation_conversation_preserves_twenty_message_skeleton():
    messages = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"turn-{index} " + "x" * 5000,
        }
        for index in range(20)
    ]

    selected = bounded_interpretation_conversation(messages, per_message_chars=600)

    assert len(selected) == 20
    assert selected[0]["content"].startswith("turn-0 ")
    assert selected[-1]["content"].startswith("turn-19 ")
    assert all(len(item["content"]) <= 600 for item in selected)
