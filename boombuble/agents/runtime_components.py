"""Composable policy, decision-loop, and tool-execution boundaries for ReAct."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from boombuble.agents.capabilities import tool_allowed_in_mode

ToolResult = tuple[dict[str, Any], list[dict[str, Any]]]


@dataclass(frozen=True)
class AgentPolicy:
    """Deterministic maximum-effect policy for one Agent turn."""

    execution_mode: str
    allowed_tools: frozenset[str] = field(default_factory=frozenset)

    def authorization_rejection(self, tool_name: str) -> dict[str, Any] | None:
        if not tool_allowed_in_mode(tool_name, self.execution_mode):
            return {
                "ok": False,
                "error": "agent_execution_mode_forbidden",
                "message": (
                    f"本轮执行模式为 {self.execution_mode}，未授权修改或运行画布"
                ),
            }
        if tool_name not in self.allowed_tools:
            return {
                "ok": False,
                "error": "skill_capability_forbidden",
                "message": "当前 Skill 不允许该工具",
            }
        return None


@dataclass(frozen=True)
class DecisionLoopEvent[DecisionT]:
    kind: Literal["heartbeat", "result"]
    decision: DecisionT | None = None
    meta: dict[str, Any] = field(default_factory=dict)


class DecisionLoop[DecisionT]:
    """Run one cancellable model decision with bounded heartbeat events."""

    def __init__(self, *, timeout_sec: float, heartbeat_interval_sec: float) -> None:
        self.timeout_sec = max(0.01, float(timeout_sec))
        self.heartbeat_interval_sec = max(0.01, float(heartbeat_interval_sec))

    async def run(
        self,
        decide: Callable[[], Awaitable[tuple[DecisionT, dict[str, Any]]]],
    ) -> AsyncIterator[DecisionLoopEvent[DecisionT]]:
        task = asyncio.create_task(decide())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout_sec
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise RuntimeError("Agent 模型响应超时，请检查当前模型配置后重试。")
                try:
                    decision, meta = await asyncio.wait_for(
                        asyncio.shield(task),
                        timeout=min(self.heartbeat_interval_sec, remaining),
                    )
                    yield DecisionLoopEvent(
                        kind="result",
                        decision=decision,
                        meta=meta if isinstance(meta, dict) else {},
                    )
                    return
                except TimeoutError:
                    if loop.time() >= deadline:
                        raise RuntimeError(
                            "Agent 模型响应超时，请检查当前模型配置后重试。"
                        ) from None
                    yield DecisionLoopEvent(kind="heartbeat")
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


class ToolExecutor:
    """Policy-enforced adapter around the single runtime's tool implementation."""

    def __init__(
        self,
        *,
        policy: AgentPolicy,
        get_graph: Callable[[], Awaitable[dict[str, Any]]],
        execute_authorized: Callable[[str, dict[str, Any]], Awaitable[ToolResult]],
    ) -> None:
        self.policy = policy
        self.get_graph = get_graph
        self.execute_authorized = execute_authorized

    async def execute(self, tool_name: str, args: dict[str, Any]) -> ToolResult:
        rejection = self.policy.authorization_rejection(tool_name)
        if rejection is not None:
            return {**rejection, **await self.get_graph()}, []
        return await self.execute_authorized(tool_name, dict(args))
