import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from boombuble import worker
from boombuble.orchestrator.node_execution import NodeExecutionRequest, NodeExecutionResult


class _Session:
    async def get(self, model, identifier):
        if model is worker.User:
            return SimpleNamespace(id=identifier, role="user")
        return None


class _Factory:
    def __call__(self):
        return self

    async def __aenter__(self):
        return _Session()

    async def __aexit__(self, *_args):
        return None


async def test_worker_is_the_only_generation_boundary_and_completes_by_lease(monkeypatch):
    task_id = uuid.uuid4()
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()), node_id="node", kind="text", content="正文"
    )
    task = SimpleNamespace(id=task_id, input_json=request.model_dump(), lease_token="lease")
    service = SimpleNamespace(
        claim=AsyncMock(return_value=task),
        complete=AsyncMock(return_value=True),
        fail=AsyncMock(),
    )
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(worker, "_canvas_heartbeat_loop", AsyncMock())
    execute = AsyncMock(
        return_value=NodeExecutionResult(
            kind="text",
            output={"text": "正文"},
            node_patch={"id": "node", "kind": "text", "status": "success", "content": "正文"},
        )
    )
    monkeypatch.setattr(worker, "execute_node", execute)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result == {"ok": True, "stale": False}
    execute.assert_awaited_once_with(request)
    service.complete.assert_awaited_once()
    assert service.complete.await_args.args[1] == "lease"


async def test_worker_hydrates_provider_model_and_config_from_queued_snapshot(monkeypatch):
    task_id = uuid.uuid4()
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()), node_id="node", kind="gen_image", prompt="产品图"
    )
    provider_snapshot = {
        "name": "queued-provider",
        "capability": "image",
        "model": "queued-model",
        "config_version": 12,
        "config": {"workflow": "queued-v12"},
    }
    input_json = {
        **request.model_dump(mode="json"),
        "snapshot": {
            "input_fingerprint": "queued-fingerprint",
            "provider": provider_snapshot,
        },
    }
    task = SimpleNamespace(id=task_id, input_json=input_json, lease_token="lease")
    service = SimpleNamespace(
        claim=AsyncMock(return_value=task),
        complete=AsyncMock(return_value=True),
        fail=AsyncMock(),
    )
    execute = AsyncMock(
        return_value=NodeExecutionResult(
            kind="gen_image",
            output={},
            node_patch={"id": "node", "kind": "gen_image", "status": "success"},
        )
    )
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(worker, "_canvas_heartbeat_loop", AsyncMock())
    monkeypatch.setattr(worker, "execute_node", execute)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result == {"ok": True, "stale": False}
    executed = execute.await_args.args[0]
    assert executed.provider == "queued-provider"
    assert executed.model == "queued-model"
    assert executed.provider_config_version == 12
    assert executed.provider_config_snapshot == provider_snapshot
    assert executed.input_fingerprint == "queued-fingerprint"


async def test_duplicate_delivery_never_calls_provider(monkeypatch):
    task_id = uuid.uuid4()
    service = SimpleNamespace(claim=AsyncMock(return_value=None))
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    execute = AsyncMock()
    monkeypatch.setattr(worker, "execute_node", execute)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result["skipped"] is True
    execute.assert_not_awaited()


async def test_worker_reauthorizes_private_media_before_provider_execution(monkeypatch):
    task_id = uuid.uuid4()
    actor_id = uuid.uuid4()
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()),
        node_id="node",
        kind="gen_image",
        prompt="产品图",
        reference_uris=["file:///private/reference.png"],
    )
    task = SimpleNamespace(
        id=task_id,
        input_json=request.model_dump(),
        lease_token="lease",
        created_by_user_id=actor_id,
        source="agent",
    )
    service = SimpleNamespace(
        claim=AsyncMock(return_value=task),
        complete=AsyncMock(),
        fail=AsyncMock(return_value=True),
    )
    authorize = AsyncMock(side_effect=RuntimeError("access revoked"))
    execute = AsyncMock()
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(worker, "ensure_uris_access", authorize)
    monkeypatch.setattr(worker, "execute_node", execute)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result["error"] == "media_access_revoked"
    authorize.assert_awaited_once()
    assert authorize.await_args.args[1] == ["file:///private/reference.png"]
    assert authorize.await_args.args[2].id == actor_id
    service.fail.assert_awaited_once()
    diagnostics = service.fail.await_args.kwargs["diagnostics"]
    assert diagnostics["provider_invoked"] is False
    assert diagnostics["cost_cny"] == 0.0
    execute.assert_not_awaited()


async def test_worker_fails_closed_when_user_task_actor_was_deleted(monkeypatch):
    task_id = uuid.uuid4()
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()), node_id="node", kind="text", content="正文"
    )
    task = SimpleNamespace(
        id=task_id,
        input_json=request.model_dump(),
        lease_token="lease",
        created_by_user_id=None,
        source="manual",
    )
    service = SimpleNamespace(
        claim=AsyncMock(return_value=task),
        fail=AsyncMock(return_value=True),
    )
    execute = AsyncMock()
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(worker, "execute_node", execute)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result == {"ok": False, "error": "task_actor_missing"}
    service.fail.assert_awaited_once()
    diagnostics = service.fail.await_args.kwargs["diagnostics"]
    assert diagnostics["provider_invoked"] is False
    assert diagnostics["cost_cny"] == 0.0
    execute.assert_not_awaited()


async def test_timeout_reconciles_provider_task_without_resubmission(monkeypatch):
    task_id = uuid.uuid4()
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()), node_id="node", kind="gen_video", prompt="镜头"
    )
    task = SimpleNamespace(id=task_id, input_json=request.model_dump(), lease_token="lease")
    reconciled = NodeExecutionResult(
        kind="gen_video",
        output={"provider_task_id": "task-123"},
        node_patch={"id": "node", "kind": "gen_video", "status": "success"},
    )
    service = SimpleNamespace(
        claim=AsyncMock(return_value=task),
        complete=AsyncMock(return_value=True),
        fail=AsyncMock(),
    )
    monkeypatch.setattr(worker, "get_session_factory", lambda: _Factory())
    monkeypatch.setattr(worker, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(worker, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(worker, "_canvas_heartbeat_loop", AsyncMock())
    monkeypatch.setattr(
        worker,
        "execute_node",
        AsyncMock(side_effect=TimeoutError("video task timeout: task-123")),
    )
    query = AsyncMock(return_value=reconciled)
    monkeypatch.setattr(worker, "query_node_result", query)

    result = await worker.run_canvas_task({}, str(task_id))

    assert result == {"ok": True, "reconciled": True, "stale": False}
    query.assert_awaited_once_with(request, "task-123")
    service.complete.assert_awaited_once_with(task_id, "lease", reconciled)
    service.fail.assert_not_awaited()


async def test_transient_heartbeat_failure_is_logged_without_escaping(monkeypatch):
    stop = asyncio.Event()

    class _FailingFactory:
        def __call__(self):
            return self

        async def __aenter__(self):
            stop.set()
            raise RuntimeError("database temporarily unavailable")

        async def __aexit__(self, *_args):
            return None

    logged = MagicMock()
    monkeypatch.setattr(worker, "get_session_factory", lambda: _FailingFactory())
    monkeypatch.setattr(worker.log, "exception", logged)

    await worker._canvas_heartbeat_loop(uuid.uuid4(), "lease", stop, interval_seconds=0)

    logged.assert_called_once()


def test_api_and_agent_contain_no_provider_execution_or_cancellation_calls():
    root = Path(__file__).resolve().parents[1]
    for relative in ["boombuble/api/routes_jobs.py", "boombuble/agents/react_agent.py"]:
        source = (root / relative).read_text(encoding="utf-8")
        assert "execute_node(" not in source
        assert "execute_manual_node(" not in source
        assert "run_gen_" not in source
        assert "cancel_node(" not in source


def test_completion_checks_lease_and_cancel_before_artifacts_or_canvas_patch():
    source = (
        Path(__file__).resolve().parents[1] / "boombuble/orchestrator/canvas_tasks.py"
    ).read_text(encoding="utf-8")
    complete = source[source.index("async def complete") : source.index("async def fail")]
    guard = complete.index("task.cancel_requested_at is not None")
    assert guard < complete.index("Artifact(")
    assert guard < complete.index("CanvasService(self.session).apply_task_result")


def test_worker_registers_canvas_generation_cancel_and_periodic_recovery():
    assert worker.run_canvas_task in worker.WorkerSettings.functions
    assert worker.cancel_canvas_task in worker.WorkerSettings.functions
    assert worker.resume_agent_run in worker.WorkerSettings.functions
    assert any(
        job.coroutine is worker._recover_stale_tasks for job in worker.WorkerSettings.cron_jobs
    )
