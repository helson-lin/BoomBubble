"""Opt-in PostgreSQL + Redis + Arq Worker delivery smoke tests."""

from __future__ import annotations

import json
import os
import uuid
from collections import deque
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from arq import create_pool
from arq.connections import RedisSettings
from arq.worker import Worker
from sqlalchemy import delete, select

from boombuble import worker as worker_module
from boombuble.agents import react_agent, run_resume
from boombuble.agents.turn_contract import INTERPRET_SYSTEM
from boombuble.api import routes_jobs
from boombuble.api.main import app
from boombuble.config import get_settings
from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import (
    AgentRun,
    AgentRunTask,
    JobTask,
    JobTaskAttempt,
    Message,
    OutboxEvent,
    Project,
    ProviderConfig,
    User,
)
from boombuble.llm.base import ChatMessage, LLMClient, LLMResponse
from boombuble.orchestrator.node_execution import NodeExecutionResult
from boombuble.outbox import dispatch_pending_events
from boombuble.provider_config import clear_provider_overrides, clear_runtime_caches
from boombuble.security import hash_password

pytestmark = pytest.mark.asyncio


class ScriptedLLMClient(LLMClient):
    """Queue-backed external-port substitute that still exercises structured parsing.

    The agent turn opens with a goal-interpretation call before it reaches the
    coordinator, and both arrive here. Only coordinator decisions are scripted;
    interpretation is answered from `goal_spec` so the queue stays aligned with
    the decisions a test means to drive.
    """

    provider = "newapi"
    supports_multimodal = True

    def __init__(
        self,
        responses: Iterable[tuple[dict[str, Any], dict[str, int]]],
        *,
        goal_spec: dict[str, Any] | None = None,
    ) -> None:
        self.responses = deque(responses)
        self.calls: list[list[ChatMessage]] = []
        self.usages: list[dict[str, int]] = []
        self.goal_spec = goal_spec or {
            "summary": "执行画布上的目标节点",
            "request_kind": "image",
            "units": "single",
            "needs_clarification": False,
            "question_status": "not_needed",
            "turn_relation": "new_task",
        }

    @property
    def reported_tokens(self) -> tuple[int, int]:
        """Prompt/completion totals this port handed back, across all calls."""

        return (
            sum(item["prompt_tokens"] for item in self.usages),
            sum(item["completion_tokens"] for item in self.usages),
        )

    @property
    def coordinator_calls(self) -> list[list[ChatMessage]]:
        """Decision calls only — what a fencing assertion means to count."""

        return [item for item in self.calls if not self._is_interpretation(item)]

    @staticmethod
    def _is_interpretation(messages: list[ChatMessage]) -> bool:
        head = messages[0] if messages else None
        content = head.get("content") if isinstance(head, dict) else getattr(head, "content", "")
        return str(content or "").startswith(INTERPRET_SYSTEM[:40])

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        response_format_json: bool = False,
        model: str | None = None,
    ) -> LLMResponse:
        del temperature, response_format_json
        self.calls.append(messages)
        if self._is_interpretation(messages):
            payload: dict[str, Any] = self.goal_spec
            usage = {"prompt_tokens": 20, "completion_tokens": 5}
        else:
            if not self.responses:
                raise AssertionError(
                    "scripted LLM received an unexpected extra coordinator call"
                )
            payload, usage = self.responses.popleft()
        self.usages.append(usage)
        return LLMResponse(
            content=json.dumps(payload, ensure_ascii=False),
            model=model or "sandbox-llm",
            provider=self.provider,
            usage=usage,
        )


def _assert_isolated_integration_targets() -> Any:
    settings = get_settings()
    database_name = urlsplit(settings.database_url).path.rstrip("/").rsplit("/", 1)[-1]
    redis_db = urlsplit(settings.redis_url).path.rstrip("/").rsplit("/", 1)[-1]
    if not database_name.endswith("_test") or redis_db != "15":
        pytest.fail("real integration requires an isolated *_test database and Redis DB 15")
    return settings


@pytest.fixture(autouse=True)
def _isolate_provider_overrides():
    """Reset the provider-override cache around every test in this module.

    `refresh_provider_overrides` keeps a process-local TTL, so a test that
    seeds its own ProviderConfig rows within that window of an earlier test
    silently reads the earlier snapshot and resolves no pricing.
    """

    clear_provider_overrides()
    clear_runtime_caches()
    yield
    clear_provider_overrides()
    clear_runtime_caches()


def _parse_sse(payload: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for frame in payload.split("\n\n"):
        data = "\n".join(
            line.removeprefix("data: ")
            for line in frame.splitlines()
            if line.startswith("data: ")
        )
        if data:
            parsed = json.loads(data)
            assert isinstance(parsed, dict)
            events.append(parsed)
    return events


def _stream_digest(events: list[dict[str, Any]]) -> str:
    """Readable account of an agent stream, for assertion messages."""

    lines = []
    for event in events:
        kind = str(event.get("type") or "?")
        detail = event.get("error") or event.get("message") or event.get("run_status") or ""
        lines.append(f"  {kind}: {str(detail)[:200]}" if detail else f"  {kind}")
    return "agent stream:\n" + ("\n".join(lines) or "  <empty>")


async def _dispatch_and_run_worker(
    *,
    settings: Any,
    factory: Any,
    functions: list[Any],
    expected_dispatches: int,
) -> None:
    redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    worker = Worker(
        functions=functions,
        redis_pool=redis,
        burst=True,
        max_burst_jobs=1,
        max_jobs=1,
        poll_delay=0.01,
        job_timeout=30,
        keep_result=0,
        handle_signals=False,
    )
    try:
        async with factory() as session:
            dispatched = await dispatch_pending_events(session, redis)
        assert dispatched == expected_dispatches
        await worker.async_run()
    finally:
        await worker.close()


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_INTEGRATION") != "1",
    reason="opt-in PostgreSQL + Redis + Arq Worker integration test",
)
async def test_real_api_outbox_worker_text_node_round_trip():
    """Exercise the public enqueue path and real worker without a paid provider."""

    settings = _assert_isolated_integration_targets()

    suffix = uuid.uuid4().hex[:12]
    username = f"worker-smoke-{suffix}"
    password = f"worker-smoke-password-{suffix}"
    factory = get_session_factory()
    user_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    job_id: str | None = None
    task_id: str | None = None
    arq_worker: Worker | None = None

    async with factory() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            timeout=30,
        ) as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200, login.text

            created = await client.post(
                "/api/v1/video-jobs",
                json={
                    "project_name": f"worker-smoke-{suffix}",
                    "work_mode": "free",
                    "variant_count": 1,
                },
            )
            assert created.status_code == 201, created.text
            job_id = created.json()["job_id"]
            project_id = uuid.UUID(created.json()["project_id"])

            saved = await client.put(
                f"/api/v1/video-jobs/{job_id}/free-graph",
                json={
                    "nodes": [
                        {
                            "id": "smoke-text",
                            "kind": "text",
                            "title": "无费用冒烟正文",
                            "content": "真实 Worker 已完成",
                            "prompt": "",
                        }
                    ],
                    "edges": [],
                },
            )
            assert saved.status_code == 200, saved.text
            saved_revision = int(saved.json()["revision"])

            queued = await client.post(
                f"/api/v1/video-jobs/{job_id}/canvas-tasks",
                json={
                    "node_ids": ["smoke-text"],
                    "scope": "selected",
                    "force": False,
                    "client_request_id": f"worker-smoke-{suffix}",
                },
            )
            assert queued.status_code == 202, queued.text
            task_id = queued.json()["tasks"][0]["id"]
            assert queued.json()["tasks"][0]["status"] == "pending"

            async with factory() as session:
                outbox = await session.scalar(
                    select(OutboxEvent).where(
                        OutboxEvent.aggregate_id == uuid.UUID(task_id)
                    )
                )
                assert outbox is not None
                assert outbox.status == "sent"

            redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            arq_worker = Worker(
                functions=[worker_module.run_canvas_task],
                redis_pool=redis,
                burst=True,
                max_burst_jobs=1,
                max_jobs=1,
                poll_delay=0.01,
                job_timeout=30,
                keep_result=0,
                handle_signals=False,
            )
            await arq_worker.async_run()

            task_response = await client.get(
                f"/api/v1/video-jobs/{job_id}/canvas-tasks/{task_id}"
            )
            assert task_response.status_code == 200, task_response.text
            task_payload = task_response.json()
            assert task_payload["status"] == "success"
            assert task_payload["provider"] == "local"
            assert task_payload["model"] is None
            assert task_payload["cost_cny"] == 0.0
            assert task_payload["output"]["provider_invoked"] is False

            graph_response = await client.get(
                f"/api/v1/video-jobs/{job_id}/free-graph"
            )
            assert graph_response.status_code == 200, graph_response.text
            graph = graph_response.json()
            assert int(graph["revision"]) > saved_revision
            node = next(item for item in graph["nodes"] if item["id"] == "smoke-text")
            assert node["status"] == "success"
            assert node["content"] == "真实 Worker 已完成"

            async with factory() as session:
                task = await session.get(JobTask, uuid.UUID(task_id))
                attempt = await session.scalar(
                    select(JobTaskAttempt).where(
                        JobTaskAttempt.task_id == uuid.UUID(task_id)
                    )
                )
                assert task is not None and task.status == "success"
                assert attempt is not None and attempt.status == "success"

            deleted = await client.delete(f"/api/v1/video-jobs/{job_id}")
            assert deleted.status_code == 204, deleted.text
            project_id = None
    finally:
        if arq_worker is not None:
            await arq_worker.close()
        async with factory() as session:
            if task_id is not None:
                await session.execute(
                    delete(OutboxEvent).where(
                        OutboxEvent.aggregate_id == uuid.UUID(task_id)
                    )
                )
            if project_id is not None:
                await session.execute(delete(Project).where(Project.id == project_id))
            if user_id is not None:
                await session.execute(delete(User).where(User.id == user_id))
            await session.commit()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_INTEGRATION") != "1",
    reason="opt-in PostgreSQL + Redis + Arq Worker integration test",
)
async def test_real_agent_wait_worker_resume_round_trip(monkeypatch: pytest.MonkeyPatch):
    """Exercise persisted Agent wait, canvas delivery, and fenced background resume."""

    settings = _assert_isolated_integration_targets()
    fast_settings = settings.model_copy(
        update={
            "react_task_wait_timeout_sec": 0.02,
            "react_task_poll_interval_sec": 0.01,
            "react_cost_confirmation_cny": 100.0,
        }
    )
    monkeypatch.setattr(routes_jobs, "get_settings", lambda: fast_settings)
    monkeypatch.setattr(run_resume, "get_settings", lambda: fast_settings)

    # Paid media submission always needs an explicit user approval, so the cost
    # threshold above no longer bypasses it. This test exercises the persisted
    # wait and fenced resume, not the approval handshake, which is covered by
    # tests/test_react_agent.py — so stand in a runtime that pre-approves.
    class AutoApprovedRuntime(react_agent.ReactAgentRuntime):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs.setdefault("media_auto_approve", True)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(react_agent, "ReactAgentRuntime", AutoApprovedRuntime)
    monkeypatch.setattr(run_resume, "ReactAgentRuntime", AutoApprovedRuntime)

    scripted_llm = ScriptedLLMClient(
        [
            (
                {
                    "action": "tool",
                    "summary": "执行目标图片节点",
                    "tool_name": "canvas_run_node",
                    "tool_input": {"node_id": "sandbox-image"},
                    "message": "",
                    "options": [],
                },
                {"prompt_tokens": 40, "completion_tokens": 10},
            ),
            (
                {
                    "action": "respond",
                    "summary": "图片节点已经完成",
                    "tool_name": "",
                    "tool_input": {},
                    "message": "图片已经生成并写回画布。",
                    "options": [],
                },
                {"prompt_tokens": 30, "completion_tokens": 8},
            ),
        ]
    )
    monkeypatch.setattr(react_agent, "get_llm_client", lambda *_args, **_kwargs: scripted_llm)

    provider_calls: list[str] = []

    async def execute_sandbox_image(request: Any) -> NodeExecutionResult:
        provider_calls.append(request.node_id)
        return NodeExecutionResult(
            kind="gen_image",
            output={
                "message": "sandbox image complete",
                "provider_invoked": True,
                "cost_cny": 0.20,
                "provider_request_id": "sandbox-request-1",
            },
            node_patch={
                "id": "sandbox-image",
                "kind": "gen_image",
                "status": "success",
                "message": "sandbox image complete",
                "outputUri": "sandbox://image/1",
                "previewUrl": "sandbox://image/1",
                "previewKind": "image",
                "variantCount": 1,
                "variants": [],
                "selectedVariantId": None,
            },
        )

    monkeypatch.setattr(worker_module, "execute_node", execute_sandbox_image)

    suffix = uuid.uuid4().hex[:12]
    username = f"agent-resume-{suffix}"
    password = f"agent-resume-password-{suffix}"
    factory = get_session_factory()
    user_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    provider_ids: list[uuid.UUID] = []
    run_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None

    async with factory() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        llm_config = ProviderConfig(
            provider="newapi",
            capability="llm",
            version=1,
            enabled=True,
            is_default=True,
            base_url="https://sandbox.invalid/v1",
            default_model="sandbox-llm",
            models_json=["sandbox-llm"],
            config_json={
                "pricing": {
                    "sandbox-llm": {
                        "input_per_1k_tokens": 0.001,
                        "output_per_1k_tokens": 0.002,
                    }
                }
            },
            last_test_status="success",
            created_by_user_id=user.id,
            updated_by_user_id=user.id,
        )
        image_config = ProviderConfig(
            provider="volcengine",
            capability="image",
            version=1,
            enabled=True,
            is_default=True,
            base_url="https://sandbox.invalid/v1",
            default_model="doubao-seedream-5-0-lite-260128",
            models_json=["doubao-seedream-5-0-lite-260128"],
            config_json={
                "pricing": {
                    "doubao-seedream-5-0-lite-260128": {
                        "per_output": 0.25,
                        "p50_seconds": 0.01,
                    }
                }
            },
            last_test_status="success",
            created_by_user_id=user.id,
            updated_by_user_id=user.id,
        )
        session.add_all([llm_config, image_config])
        await session.flush()
        provider_ids = [llm_config.id, image_config.id]
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            timeout=30,
        ) as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200, login.text

            created = await client.post(
                "/api/v1/video-jobs",
                json={
                    "project_name": f"agent-resume-{suffix}",
                    "work_mode": "free",
                    "variant_count": 1,
                },
            )
            assert created.status_code == 201, created.text
            job_id = created.json()["job_id"]
            project_id = uuid.UUID(created.json()["project_id"])

            saved = await client.put(
                f"/api/v1/video-jobs/{job_id}/free-graph",
                json={
                    "nodes": [
                        {
                            "id": "sandbox-image",
                            "kind": "gen_image",
                            "title": "真实恢复图片",
                            "prompt": "一张用于真实恢复链路测试的图片",
                            "model": "doubao-seedream-5-0-lite-260128",
                            "modelProvider": "volcengine",
                            "variantCount": 1,
                        }
                    ],
                    "edges": [],
                },
            )
            assert saved.status_code == 200, saved.text

            streamed = await client.post(
                f"/api/v1/video-jobs/{job_id}/agent-stream",
                json={
                    # Image generation needs an explicit ratio from the user,
                    # otherwise the agent stops to ask and never queues a task.
                    "message": "生成这个图片节点，用 9:16 竖图",
                    "execution_mode": "execute",
                    "client_request_id": f"agent-resume-{suffix}",
                },
            )
            assert streamed.status_code == 200, streamed.text
            events = _parse_sse(streamed.text)
            pending_event = next(
                (event for event in events if event.get("type") == "task.pending"), None
            )
            # Report the stream when the node never reached the queue: a bare
            # next() here raises StopIteration, which asyncio reports as an
            # unrelated RuntimeError and hides why the run stopped.
            assert pending_event is not None, _stream_digest(events)
            terminal = next(
                (event for event in reversed(events) if event.get("type") == "done"), None
            )
            assert terminal is not None, _stream_digest(events)
            run_id = uuid.UUID(str(terminal["run_id"]))
            task_id = uuid.UUID(str(pending_event["task_id"]))
            assert terminal["run_status"] == "waiting_task"
            assert terminal["persisted"] is True

            async with factory() as session:
                run = await session.get(AgentRun, run_id)
                task = await session.get(JobTask, task_id)
                link = await session.get(AgentRunTask, (run_id, task_id))
                assistant = await session.get(Message, run.assistant_message_id if run else None)
                assert run is not None and run.status == "waiting_task"
                assert run.resume_generation == 0
                assert run.checkpoint_json["turn_scope"]["task_ids"] == [str(task_id)]
                assert task is not None and task.status == "pending"
                assert task.source == "agent"
                assert task.agent_run_id == run_id
                assert link is not None and link.node_id == "sandbox-image"
                assert assistant is not None and assistant.status == "completed"
                assert assistant.content == "媒体任务仍在后台生成。任务状态变化后可以继续本轮目标。"

            await _dispatch_and_run_worker(
                settings=settings,
                factory=factory,
                functions=[worker_module.run_canvas_task],
                expected_dispatches=1,
            )
            assert provider_calls == ["sandbox-image"]

            async with factory() as session:
                task = await session.get(JobTask, task_id)
                run = await session.get(AgentRun, run_id)
                assert task is not None and task.status == "success"
                assert task.output_json["cost_cny"] == pytest.approx(0.20)
                assert run is not None and run.status == "resume_pending"
                assert run.resume_generation == 1
                assert float(run.media_estimated_cost_cny or 0) == pytest.approx(0.25)
                assert float(run.media_settled_cost_cny or 0) == pytest.approx(0.20)
                assert run.media_task_count == 1
                assert run.media_output_count == 1

            stale = await run_resume.resume_agent_run_from_checkpoint(run_id, 0)
            assert stale == {"ok": True, "skipped": True}
            assert len(scripted_llm.coordinator_calls) == 1

            await _dispatch_and_run_worker(
                settings=settings,
                factory=factory,
                functions=[worker_module.resume_agent_run],
                expected_dispatches=1,
            )

            async with factory() as session:
                run = await session.get(AgentRun, run_id)
                task = await session.get(JobTask, task_id)
                assistant = await session.get(Message, run.assistant_message_id if run else None)
                assert run is not None and run.status == "completed"
                assert run.resume_generation == 1
                # The run must bank every token the LLM port reported,
                # interpretation round-trips included.
                assert (run.input_tokens, run.output_tokens) == scripted_llm.reported_tokens
                # Priced at the sandbox-llm rates this test seeds above, so
                # the figure follows the tokens instead of being pinned.
                billed_in, billed_out = scripted_llm.reported_tokens
                expected_llm_cost = billed_in * 0.001 / 1000 + billed_out * 0.002 / 1000
                assert float(run.llm_estimated_cost_cny or 0) == pytest.approx(
                    expected_llm_cost
                )
                assert run.llm_cost_unknown is False
                assert float(run.media_estimated_cost_cny or 0) == pytest.approx(0.25)
                assert float(run.media_settled_cost_cny or 0) == pytest.approx(0.20)
                assert run.media_cost_unknown is False
                assert assistant is not None and assistant.status == "completed"
                assert assistant.content == "图片已经生成并写回画布。"
                assert assistant.meta["resumed"] is True
                assert task is not None and task.output_json["provider_invoked"] is True

            graph_response = await client.get(f"/api/v1/video-jobs/{job_id}/free-graph")
            assert graph_response.status_code == 200, graph_response.text
            node = next(
                item for item in graph_response.json()["nodes"] if item["id"] == "sandbox-image"
            )
            assert node["status"] == "success"
            assert node["outputUri"] == "sandbox://image/1"

            duplicate = await run_resume.resume_agent_run_from_checkpoint(run_id, 1)
            assert duplicate == {"ok": True, "skipped": True}
            assert len(scripted_llm.coordinator_calls) == 2
            assert provider_calls == ["sandbox-image"]

            deleted = await client.delete(f"/api/v1/video-jobs/{job_id}")
            assert deleted.status_code == 204, deleted.text
            project_id = None
    finally:
        async with factory() as session:
            outbox_aggregate_ids = [
                aggregate_id for aggregate_id in (task_id, run_id) if aggregate_id is not None
            ]
            if outbox_aggregate_ids:
                await session.execute(
                    delete(OutboxEvent).where(
                        OutboxEvent.aggregate_id.in_(outbox_aggregate_ids)
                    )
                )
            if project_id is not None:
                await session.execute(delete(Project).where(Project.id == project_id))
            if provider_ids:
                await session.execute(
                    delete(ProviderConfig).where(ProviderConfig.id.in_(provider_ids))
                )
            if user_id is not None:
                await session.execute(delete(User).where(User.id == user_id))
            await session.commit()
        clear_provider_overrides()
        clear_runtime_caches()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
