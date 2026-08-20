import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from boombuble.api import routes_jobs
from boombuble.orchestrator.service import OrchestratorService
from boombuble.schemas.api import AgentMessageRequest, CreateVideoJobRequest
from boombuble.schemas.enums import JobStatus


def _user():
    return SimpleNamespace(id=str(uuid.uuid4()), role="owner")


def test_agent_event_audit_payload_does_not_duplicate_full_graph():
    compact = routes_jobs._agent_event_output(
        {
            "output": {
                "message": "画布已更新",
                "revision": 9,
                "nodes": [{"id": f"node-{index}"} for index in range(80)],
                "edges": [{"from": "a", "to": "b"}],
            }
        }
    )

    assert "nodes" not in compact
    assert "edges" not in compact
    assert compact["graph_summary"]["node_count"] == 80
    assert compact["graph_summary"]["edge_count"] == 1
    assert len(compact["graph_summary"]["node_ids"]) == 50


def test_agent_event_audit_payload_preserves_top_level_failure_state():
    compact = routes_jobs._agent_event_output(
        {
            "type": "tool.result",
            "status": "failed",
            "summary": "provider failed",
            "recovered_error_stage": "tool.canvas_run_node",
        }
    )

    assert compact == {
        "status": "failed",
        "summary": "provider failed",
        "recovered_error_stage": "tool.canvas_run_node",
    }


def test_project_cover_uses_latest_canvas_image_node(monkeypatch):
    monkeypatch.setattr(
        routes_jobs,
        "get_settings",
        lambda: SimpleNamespace(storage_public_base_url=""),
    )
    project = SimpleNamespace(
        canvas_graphs=[
            SimpleNamespace(
                version=4,
                nodes=[
                    SimpleNamespace(
                        node_type="gen_image",
                        updated_at=datetime.now(UTC),
                        config_json={
                            "status": "success",
                            "outputUri": "s3://boombubble/jobs/project/cover.jpg",
                        },
                    )
                ],
            )
        ]
    )
    job = SimpleNamespace(product_brief={}, artifacts=[])

    uri, url, count = routes_jobs._project_cover(job, project)

    assert uri == "s3://boombubble/jobs/project/cover.jpg"
    assert url == "/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fproject%2Fcover.jpg"
    assert count == 0


def test_project_cover_proxies_configured_private_oss_domain(monkeypatch):
    monkeypatch.setattr(
        routes_jobs,
        "get_settings",
        lambda: SimpleNamespace(storage_public_base_url="https://oss.helson-lin.cn"),
    )
    job = SimpleNamespace(
        product_brief={
            "assets": {
                "images": [
                    "https://oss.helson-lin.cn/jobs/project/cover.jpg",
                ]
            }
        },
        artifacts=[],
    )

    uri, url, _ = routes_jobs._project_cover(job)

    assert uri == "https://oss.helson-lin.cn/jobs/project/cover.jpg"
    assert url == "/api/v1/media?uri=https%3A%2F%2Foss.helson-lin.cn%2Fjobs%2Fproject%2Fcover.jpg"


def test_agent_session_summary_uses_first_user_and_latest_message():
    timestamp = datetime.now(UTC)
    conversation = SimpleNamespace(id=uuid.uuid4(), created_at=timestamp, updated_at=timestamp)
    messages = [
        SimpleNamespace(sequence=0, role="user", content="帮我分析当前项目"),
        SimpleNamespace(sequence=1, role="assistant", content="已经完成分析"),
    ]

    summary = routes_jobs._agent_session_summary(conversation, messages)

    assert summary.title == "帮我分析当前项目"
    assert summary.preview == "已经完成分析"
    assert summary.message_count == 2


async def test_agent_run_slot_blocks_live_turn_and_expires_stale_turn():
    active = SimpleNamespace(
        id=uuid.uuid4(),
        started_at=datetime.now(UTC),
        status="running",
        error_message=None,
        finished_at=None,
    )
    active_session = SimpleNamespace(
        execute=AsyncMock(),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [active])),
        # Recent activity → still live
        scalar=AsyncMock(return_value=datetime.now(UTC)),
    )

    acquired = await routes_jobs._acquire_agent_run_slot(
        active_session, uuid.uuid4(), lease_seconds=1800, idle_seconds=600
    )

    assert acquired is False
    assert active.status == "running"

    stale = SimpleNamespace(
        id=uuid.uuid4(),
        started_at=datetime.now(UTC) - timedelta(hours=2),
        status="running",
        error_message=None,
        finished_at=None,
    )
    stale_session = SimpleNamespace(
        execute=AsyncMock(),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [stale])),
        scalar=AsyncMock(return_value=None),
    )

    acquired = await routes_jobs._acquire_agent_run_slot(
        stale_session, uuid.uuid4(), lease_seconds=1800, idle_seconds=600
    )

    assert acquired is True
    assert stale.status == "failed"
    assert "过期" in str(stale.error_message) or "中断" in str(stale.error_message)
    assert stale.finished_at is not None


async def test_agent_run_slot_expires_idle_disconnected_turn():
    """SSE disconnect leaves status=running; idle window must free the slot."""
    idle = SimpleNamespace(
        id=uuid.uuid4(),
        started_at=datetime.now(UTC) - timedelta(minutes=3),
        status="running",
        error_message=None,
        finished_at=None,
    )
    session = SimpleNamespace(
        execute=AsyncMock(),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [idle])),
        # Last event long ago (or never) → idle
        scalar=AsyncMock(return_value=datetime.now(UTC) - timedelta(minutes=5)),
    )

    acquired = await routes_jobs._acquire_agent_run_slot(
        session, uuid.uuid4(), lease_seconds=3600, idle_seconds=120
    )

    assert acquired is True
    assert idle.status == "failed"
    assert "无活动" in str(idle.error_message)


@pytest.mark.parametrize("status", ["waiting_task", "resume_pending"])
async def test_agent_run_slot_blocks_background_continuations(status):
    waiting = SimpleNamespace(
        id=uuid.uuid4(),
        started_at=datetime.now(UTC),
        status=status,
        error_message=None,
        finished_at=None,
    )
    session = SimpleNamespace(
        execute=AsyncMock(),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [waiting])),
        scalar=AsyncMock(return_value=None),
    )

    acquired = await routes_jobs._acquire_agent_run_slot(
        session,
        uuid.uuid4(),
        lease_seconds=1800,
        idle_seconds=120,
        supersede_waiting=False,
    )

    assert acquired is False
    assert waiting.status == status


async def test_release_targets_only_the_run_assistant_message(monkeypatch):
    project_id = uuid.uuid4()
    assistant_message_id = uuid.uuid4()
    trigger_message_id = uuid.uuid4()
    run = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        conversation_id=uuid.uuid4(),
        assistant_message_id=assistant_message_id,
        message_id=trigger_message_id,
        status="running",
        error_message=None,
        failure_stage=None,
        finished_at=None,
    )
    job = SimpleNamespace(
        project_id=project_id,
        status=JobStatus.PLANNING.value,
        error_message=None,
    )
    session = SimpleNamespace(
        execute=AsyncMock(),
        scalars=AsyncMock(
            return_value=SimpleNamespace(all=lambda: [run])
        ),
        commit=AsyncMock(),
    )
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))

    result = await routes_jobs.release_agent_run(
        str(uuid.uuid4()), session, _user()
    )

    assert result.released == 1
    assert run.status == "cancelled"
    updates = [
        call.args[0]
        for call in session.execute.await_args_list
        if call.args and call.args[0].__class__.__name__ == "Update"
    ]
    message_updates = [statement for statement in updates if "messages" in str(statement)]
    assert len(message_updates) == 1
    compiled = message_updates[0].compile().params
    assert assistant_message_id in compiled.values()
    assert trigger_message_id not in compiled.values()
    assert "messages.role" in str(message_updates[0])


def test_agent_run_status_payload_includes_usage_and_stage():
    conversation_id = uuid.uuid4()
    run = SimpleNamespace(
        id=uuid.uuid4(),
        conversation_id=conversation_id,
        status="failed",
        wait_reason=None,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        provider="deepseek",
        model="deepseek-reasoner",
        input_tokens=1200,
        output_tokens=340,
        media_cost_cny=6.5,
        media_cost_unknown=True,
        media_task_count=2,
        media_output_count=3,
        media_estimated_cost_cny=Decimal("6.500000"),
        media_settled_cost_cny=Decimal("6.250000"),
        llm_estimated_cost_cny=None,
        llm_cost_unknown=True,
        unknown_cost_sources=["llm:deepseek/deepseek-reasoner"],
        failure_stage="decide.parse",
        error_message="LLM structured output failed",
    )
    payload = routes_jobs._agent_run_status_payload(run, active=False)
    assert payload.active is False
    assert payload.conversation_id == str(conversation_id)
    assert payload.input_tokens == 1200
    assert payload.output_tokens == 340
    assert payload.media_cost_cny == 6.5
    assert payload.media_cost_unknown is True
    assert payload.media_task_count == 2
    assert payload.media_output_count == 3
    assert payload.media_estimated_cost_cny == 6.5
    assert payload.media_settled_cost_cny == 6.25
    assert payload.llm_cost_unknown is True
    assert payload.unknown_cost_sources == ["llm:deepseek/deepseek-reasoner"]
    assert payload.failure_stage == "decide.parse"
    assert payload.provider == "deepseek"


def test_react_agent_classifies_decide_failures():
    from boombuble.agents.react_agent import ReactAgentRuntime

    assert (
        ReactAgentRuntime._classify_decide_failure(
            RuntimeError("LLM structured output failed after retries: Expecting value")
        )
        == "decide.parse"
    )
    assert (
        ReactAgentRuntime._classify_decide_failure(RuntimeError("Agent 模型响应超时"))
        == "decide.timeout"
    )
    assert (
        ReactAgentRuntime._classify_decide_failure(RuntimeError("empty model content"))
        == "decide.empty"
    )


async def test_agent_session_cannot_cross_project_boundary():
    session = SimpleNamespace(scalar=AsyncMock(return_value=None))

    with pytest.raises(HTTPException) as caught:
        await routes_jobs._project_conversation(
            session,
            project_id=uuid.uuid4(),
            session_id=str(uuid.uuid4()),
        )

    assert caught.value.status_code == 404
    assert caught.value.detail == "Agent session not found"


async def test_agent_session_replays_scoped_approval_runs_costs_and_safe_events(
    monkeypatch,
):
    project_id = uuid.uuid4()
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    message = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="需要确认费用",
        sequence=1,
        status="completed",
        created_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        meta={
            "question_options": None,
            "pending_approval": {
                "id": "approval_history",
                "operation": "media_cost",
                "target": "image",
                "revision": 3,
                "expires_at": 2_000_000_000,
                "max_cost_cny": 3.2,
            },
        },
    )
    run_id = uuid.uuid4()
    run = SimpleNamespace(
        id=run_id,
        trigger_message_id=uuid.uuid4(),
        assistant_message_id=message.id,
        execution_mode="execute",
        status="waiting_user",
        wait_reason="approval",
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        failure_stage=None,
        error_message=None,
        input_tokens=120,
        output_tokens=30,
        media_task_count=1,
        media_output_count=2,
        media_estimated_cost_cny=Decimal("3.200000"),
        media_settled_cost_cny=None,
        media_cost_cny=3.2,
        media_cost_unknown=True,
        llm_estimated_cost_cny=None,
        llm_cost_unknown=True,
        unknown_cost_sources=["llm:test:model"],
    )
    event = SimpleNamespace(
        agent_run_id=run_id,
        sequence=0,
        event_type="tool.result",
        tool_name="canvas_inspect_media",
        input_json={"authorization": "secret"},
        output_json={
            "url": "https://cdn.example/image.png?signature=private",
            "preview": "data:image/png;base64,private",
        },
        created_at=datetime.now(UTC),
    )
    session = SimpleNamespace(
        scalars=AsyncMock(
            side_effect=[
                SimpleNamespace(all=lambda: [message]),
                SimpleNamespace(all=lambda: [run]),
                SimpleNamespace(all=lambda: [event]),
            ]
        )
    )
    monkeypatch.setattr(
        routes_jobs,
        "get_authorized_job",
        AsyncMock(return_value=SimpleNamespace(project_id=project_id)),
    )
    monkeypatch.setattr(
        routes_jobs,
        "_project_conversation",
        AsyncMock(return_value=conversation),
    )
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs, "_resolve_conversation_skill", AsyncMock(return_value=None)
    )

    detail = await routes_jobs.get_agent_session(
        str(uuid.uuid4()), str(conversation.id), session, _user()
    )

    assert detail.messages[0].pending_approval.id == "approval_history"
    assert detail.messages[0].question_options == []
    assert detail.runs[0].media_estimated_cost_cny == 3.2
    assert detail.runs[0].llm_cost_unknown is True
    safe_event = detail.runs[0].events[0]
    assert safe_event.input["authorization"] == "[redacted]"
    assert safe_event.output["url"] == "https://cdn.example/image.png"
    assert safe_event.output["preview"] == "[redacted-data-url]"


@pytest.mark.parametrize("work_mode", ["agent", "free"])
async def test_agent_stream_reuses_canvas_projects(monkeypatch, work_mode):
    project_id = uuid.uuid4()
    authorize = AsyncMock(
        return_value=SimpleNamespace(
            meta={"work_mode": work_mode},
            project_id=project_id,
            trace_id=str(uuid.uuid4()),
            product_brief={},
        )
    )
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs,
        "_project_conversation",
        AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())),
    )

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(message="继续处理当前画布"),
        SimpleNamespace(),
        object(),
        _user(),
    )

    assert isinstance(response, StreamingResponse)
    assert authorize.await_args.kwargs["write"] is True
    assert response.headers["cache-control"] == "no-cache, no-transform"
    assert response.headers["x-accel-buffering"] == "no"
    assert routes_jobs.AGENT_STREAM_DELTA_INTERVAL_SECONDS > 0
    await response.body_iterator.aclose()


async def test_agent_stream_uses_selected_llm_and_authoritative_graph(monkeypatch):
    project_id = uuid.uuid4()
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        updated_at=datetime.now(UTC),
    )
    job = SimpleNamespace(
        meta={
            "work_mode": "free",
            "free_graph": {"nodes": [{"id": "forged"}], "edges": []},
            "free_graph_revision": 999,
        },
        project_id=project_id,
        trace_id=str(uuid.uuid4()),
        product_brief={},
    )
    session = SimpleNamespace(
        scalar=AsyncMock(side_effect=[conversation, -1]),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])),
        add=MagicMock(),
        add_all=MagicMock(),
        execute=AsyncMock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        rollback=AsyncMock(),
    )
    merged: dict[str, object] = {}
    authoritative_graph = {
        "nodes": [{"id": "normalized", "kind": "text"}],
        "edges": [],
        "revision": 7,
    }
    runtime_args: dict[str, object] = {}

    class FakeCanvasService:
        def __init__(self, _session):
            pass

        async def merge_job_meta(self, _job_id, updater, **_kwargs):
            merged.update(updater(dict(job.meta)))
            return dict(merged), 2

        async def get_graph(self, _job_id):
            return authoritative_graph

    class FakeRuntime:
        def __init__(self, **kwargs):
            runtime_args.update(kwargs)

        async def run(self):
            yield {"type": "message.start", "message": ""}

    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs,
        "_project_conversation",
        AsyncMock(return_value=conversation),
    )
    monkeypatch.setattr(
        routes_jobs, "_resolve_conversation_skill", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(
        routes_jobs,
        "validate_llm_selection",
        lambda provider, model: (provider, model),
    )
    monkeypatch.setattr(routes_jobs, "CanvasService", FakeCanvasService)
    monkeypatch.setattr(
        "boombuble.agents.react_agent.ReactAgentRuntime",
        FakeRuntime,
    )
    monkeypatch.setattr(
        routes_jobs,
        "_finalize_orphaned_agent_run",
        AsyncMock(),
    )
    monkeypatch.setattr(
        routes_jobs,
        "provider_runtime_snapshot",
        lambda: {
            "llm": {
                "provider": "newapi",
                "model": "fallback-model",
                "config_version": 4,
            }
        },
    )

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(
            message="使用指定模型",
            llm_provider="deepseek",
            llm_model="deepseek-reasoner",
        ),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(),
    )
    first_event = await response.body_iterator.__anext__()
    second_event = await response.body_iterator.__anext__()

    assert '"type": "session"' in first_event
    assert '"type": "message.start"' in second_event
    assert merged["llm_provider"] == "deepseek"
    assert merged["llm_model"] == "deepseek-reasoner"
    session.flush.assert_awaited_once()
    agent_run = session.add.call_args.args[0]
    assert agent_run.provider == "deepseek"
    assert agent_run.model == "deepseek-reasoner"
    assert runtime_args["job_meta"]["free_graph"] == authoritative_graph
    assert runtime_args["job_meta"]["free_graph_revision"] == 7
    assert "forged" not in str(runtime_args["job_meta"]["free_graph"])
    await response.body_iterator.aclose()


async def test_structured_reject_finishes_without_model_or_canvas_tools(monkeypatch):
    project_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    previous_message_id = uuid.uuid4()
    approval_id = "approval_reject_once"
    pending = {
        "id": approval_id,
        "operation": "delete_node",
        "target": "voice",
        "revision": 3,
        "max_cost_cny": None,
        "expires_at": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        "fingerprint": "fingerprint",
    }
    previous = SimpleNamespace(
        id=previous_message_id,
        role="assistant",
        content="是否删除配音节点？",
        status="completed",
        sequence=1,
        meta={"pending_approval": pending, "question_options": ["批准", "拒绝"]},
    )
    later = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="上一次重试未完成。",
        status="completed",
        sequence=3,
        meta={"question_options": []},
    )
    conversation = SimpleNamespace(
        id=conversation_id,
        project_id=project_id,
        updated_at=datetime.now(UTC),
    )
    approval = SimpleNamespace(
        id=approval_id,
        status="pending",
        project_id=project_id,
        conversation_id=conversation_id,
        source_message_id=previous_message_id,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        decision=None,
        decided_by_user_id=None,
        decided_at=None,
    )
    job = SimpleNamespace(
        meta={"work_mode": "free"},
        project_id=project_id,
        trace_id=str(uuid.uuid4()),
        product_brief={},
        status=JobStatus.READY.value,
    )
    scalars = AsyncMock(
        side_effect=[
            SimpleNamespace(all=lambda: []),
            SimpleNamespace(all=lambda: [previous, later]),
        ]
    )
    session = SimpleNamespace(
        scalar=AsyncMock(side_effect=[conversation, 1, approval]),
        scalars=scalars,
        add=MagicMock(),
        add_all=MagicMock(),
        execute=AsyncMock(return_value=SimpleNamespace(rowcount=1)),
        flush=AsyncMock(),
        commit=AsyncMock(),
        rollback=AsyncMock(),
    )
    merged: dict[str, object] = {}

    class FakeCanvasService:
        def __init__(self, _session):
            pass

        async def merge_job_meta(self, _job_id, updater, **_kwargs):
            merged.update(updater(dict(job.meta)))
            return dict(merged), 2

    decide = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs, "_project_conversation", AsyncMock(return_value=conversation)
    )
    monkeypatch.setattr(
        routes_jobs, "_resolve_conversation_skill", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(routes_jobs, "CanvasService", FakeCanvasService)
    monkeypatch.setattr("boombuble.agents.react_agent.chat_structured", decide)
    monkeypatch.setattr(
        routes_jobs,
        "provider_runtime_snapshot",
        lambda: {"llm": {"provider": "newapi", "model": "test", "config_version": 1}},
    )

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(
            message="拒绝执行",
            session_id=str(conversation_id),
            execution_mode="execute",
            approval={"approval_id": approval_id, "decision": "reject"},
        ),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(),
    )
    frames = [frame async for frame in response.body_iterator]

    assert any('"run_status": "completed"' in frame for frame in frames)
    assert approval.status == "rejected"
    assert previous.meta["pending_approval"] is None
    assert later.meta == {"question_options": []}
    assert merged["agent_response"] == "已取消该操作，画布和媒体任务均未执行。"
    decide.assert_not_awaited()


async def test_agent_stream_authorizes_attachments_without_persisting_turn_scope(monkeypatch):
    project_id = uuid.uuid4()
    conversation = SimpleNamespace(id=uuid.uuid4(), project_id=project_id)
    job = SimpleNamespace(
        meta={"work_mode": "free"},
        project_id=project_id,
        trace_id=str(uuid.uuid4()),
        product_brief={"assets": {"images": []}},
    )
    session = SimpleNamespace(commit=AsyncMock())
    authorize_uris = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(routes_jobs, "ensure_uris_access", authorize_uris)
    monkeypatch.setattr(
        routes_jobs,
        "_project_conversation",
        AsyncMock(return_value=conversation),
    )
    monkeypatch.setattr(
        routes_jobs, "_resolve_conversation_skill", AsyncMock(return_value=None)
    )

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(
            message="读取附件",
            reference_images=["file:///uploads/reference.png"],
            attachments=[
                {
                    "uri": "file:///uploads/brief.md",
                    "name": "brief.md",
                    "mime_type": "text/markdown",
                }
            ],
        ),
        SimpleNamespace(),
        session,
        _user(),
    )

    assert isinstance(response, StreamingResponse)
    authorize_uris.assert_awaited_once_with(
        session,
        ["file:///uploads/reference.png", "file:///uploads/brief.md"],
        ANY,
    )
    assert job.product_brief["assets"] == {"images": []}
    session.commit.assert_not_awaited()
    await response.body_iterator.aclose()


async def test_agent_stream_turns_setup_failure_into_sse_error(monkeypatch):
    project_id = uuid.uuid4()
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        updated_at=datetime.now(UTC),
    )
    job = SimpleNamespace(
        meta={"work_mode": "free"},
        project_id=project_id,
        trace_id=str(uuid.uuid4()),
        product_brief={},
    )
    session = SimpleNamespace(
        scalar=AsyncMock(side_effect=[conversation, -1]),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])),
        add=MagicMock(),
        add_all=MagicMock(),
        flush=AsyncMock(side_effect=RuntimeError("database unavailable")),
        rollback=AsyncMock(),
    )
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs,
        "_project_conversation",
        AsyncMock(return_value=conversation),
    )

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(message="继续处理当前画布"),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(),
    )
    event = await response.body_iterator.__anext__()

    assert '"type": "error"' in event
    assert "Agent 会话初始化失败，请重试。" in event
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize("meta", [{"work_mode": "pipeline"}, {}])
async def test_agent_stream_rejects_non_canvas_projects(monkeypatch, meta):
    monkeypatch.setattr(
        routes_jobs,
        "get_authorized_job",
        AsyncMock(return_value=SimpleNamespace(meta=meta)),
    )
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())

    with pytest.raises(HTTPException) as caught:
        await routes_jobs.stream_agent_message(
            str(uuid.uuid4()),
            AgentMessageRequest(message="继续处理当前画布"),
            SimpleNamespace(),
            object(),
            _user(),
        )

    assert caught.value.status_code == 400
    assert caught.value.detail == "job is not canvas mode"


def test_create_request_rejects_removed_planner_runtime():
    with pytest.raises(ValidationError):
        CreateVideoJobRequest(agent_runtime="planner")


async def test_orchestrator_does_not_start_agent_project_as_pipeline():
    session = SimpleNamespace(commit=AsyncMock())
    service = OrchestratorService(session)
    service.get_job = AsyncMock(
        return_value=SimpleNamespace(
            status=JobStatus.CREATED.value,
            meta={"work_mode": "agent"},
        )
    )

    assert await service.enqueue_start(uuid.uuid4()) == []
    session.commit.assert_not_awaited()
