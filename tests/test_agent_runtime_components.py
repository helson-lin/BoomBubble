import asyncio
from unittest.mock import AsyncMock

import pytest

from boombuble.agents.runtime_components import AgentPolicy, DecisionLoop, ToolExecutor


def test_agent_policy_exposes_deterministic_execution_boundaries():
    analyze = AgentPolicy(
        execution_mode="analyze",
        allowed_tools=frozenset({"canvas_query", "canvas_add_node"}),
    )
    execute = AgentPolicy(
        execution_mode="execute",
        allowed_tools=frozenset({"canvas_query"}),
    )

    assert analyze.authorization_rejection("canvas_query") is None
    assert analyze.authorization_rejection("canvas_add_node")["error"] == (
        "agent_execution_mode_forbidden"
    )
    assert execute.authorization_rejection("canvas_add_node")["error"] == (
        "skill_capability_forbidden"
    )


async def test_tool_executor_enforces_policy_before_provider_or_storage_boundary():
    get_graph = AsyncMock(return_value={"nodes": [], "edges": [], "revision": 4})
    execute_authorized = AsyncMock(return_value=({"message": "unexpected"}, []))
    executor = ToolExecutor(
        policy=AgentPolicy(
            execution_mode="analyze",
            allowed_tools=frozenset({"canvas_query", "canvas_add_node"}),
        ),
        get_graph=get_graph,
        execute_authorized=execute_authorized,
    )

    output, artifacts = await executor.execute("canvas_add_node", {"kind": "text"})

    assert output["error"] == "agent_execution_mode_forbidden"
    assert output["revision"] == 4
    assert artifacts == []
    get_graph.assert_awaited_once()
    execute_authorized.assert_not_awaited()


async def test_tool_executor_delegates_an_isolated_argument_copy():
    original = {"node_id": "copy"}

    async def execute_authorized(_tool_name, args):
        args["mutated"] = True
        return {"message": "ok"}, []

    executor = ToolExecutor(
        policy=AgentPolicy(
            execution_mode="execute",
            allowed_tools=frozenset({"canvas_query"}),
        ),
        get_graph=AsyncMock(),
        execute_authorized=execute_authorized,
    )

    await executor.execute("canvas_query", original)

    assert original == {"node_id": "copy"}


async def test_decision_loop_emits_heartbeats_before_result():
    async def decide():
        await asyncio.sleep(0.025)
        return "decision", {"input_tokens": 2}

    events = [
        event
        async for event in DecisionLoop[str](
            timeout_sec=0.1,
            heartbeat_interval_sec=0.01,
        ).run(decide)
    ]

    assert events[-1].kind == "result"
    assert events[-1].decision == "decision"
    assert events[-1].meta == {"input_tokens": 2}
    assert events[0].kind == "heartbeat"
    assert all(event.kind == "heartbeat" for event in events[:-1])


async def test_decision_loop_cancels_a_timed_out_model_call():
    cancelled = asyncio.Event()

    async def decide():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    with pytest.raises(RuntimeError, match="超时"):
        _ = [
            event
            async for event in DecisionLoop[object](
                timeout_sec=0.025,
                heartbeat_interval_sec=0.01,
            ).run(decide)
        ]

    assert cancelled.is_set()
