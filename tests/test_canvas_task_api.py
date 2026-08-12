import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.responses import JSONResponse

from boombuble.api import routes_jobs
from boombuble.schemas.api import (
    CanvasTaskCreateRequest,
    CanvasTaskRetryRequest,
    FreeNodeRunRequest,
)


def _user(role="owner"):
    return SimpleNamespace(id=str(uuid.uuid4()), role=role)


def _task(*, status="pending", task_id=None):
    now = datetime.now(UTC)
    row = SimpleNamespace(
        id=task_id or uuid.uuid4(),
        source="manual",
        node_id="node-a",
        kind="gen_image",
        batch_id=uuid.uuid4(),
        batch_sequence=0,
        run_scope="selected",
        status=status,
        progress=0,
        stage="queued",
        created_at=now,
        started_at=None,
        ended_at=None,
        cancel_requested_at=None,
        cancellation_mode=None,
        retry_of_task_id=None,
        error_message=None,
        output_json={},
    )
    row.__dict__["attempts"] = []
    return row


class _Service:
    def __init__(self):
        self.task = _task()
        self.enqueue_nodes = AsyncMock(return_value=(self.task.batch_id, [self.task]))
        self.list = AsyncMock(return_value=[self.task])
        self.get = AsyncMock(return_value=self.task)
        self.cancel = AsyncMock(return_value=self.task)
        self.retry = AsyncMock(return_value=_task(task_id=uuid.uuid4()))
        self.restore_result = AsyncMock(
            return_value={"id": "node-a", "kind": "gen_image", "status": "success"}
        )
        self.rerun_from_history = AsyncMock(return_value=_task(task_id=uuid.uuid4()))


@pytest.mark.parametrize("role", ["owner", "admin", "editor", "operator"])
async def test_canvas_task_write_roles_enqueue_without_agent(monkeypatch, role):
    service = _Service()
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", AsyncMock())

    result = await routes_jobs.create_canvas_tasks(
        str(uuid.uuid4()),
        CanvasTaskCreateRequest(
            node_ids=["node-a"],
            root_node_ids=["node-a"],
            scope="selected",
            force=False,
            client_request_id="request-1",
        ),
        object(),
        _user(role),
    )

    assert result["tasks"][0]["node_id"] == "node-a"
    assert authorize.await_args.kwargs["write"] is True
    assert "agent_message" not in service.enqueue_nodes.await_args.kwargs
    assert service.enqueue_nodes.await_args.kwargs["root_node_ids"] == ["node-a"]


async def test_enqueue_serializes_response_before_outbox_commit_expires_rows(monkeypatch):
    service = _Service()
    task_id = str(service.task.id)
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())

    async def expire_rows_after_dispatch(*_args, **_kwargs):
        service.task.__dict__.clear()

    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", expire_rows_after_dispatch)

    result = await routes_jobs.create_canvas_tasks(
        str(uuid.uuid4()),
        CanvasTaskCreateRequest(node_ids=["node-a"], client_request_id="request-expire"),
        object(),
        _user(),
    )

    assert result["tasks"][0]["id"] == task_id
    assert result["tasks"][0]["node_id"] == "node-a"


@pytest.mark.parametrize("operation", ["cancel", "retry", "rerun"])
async def test_task_mutations_serialize_before_outbox_commit_expires_rows(monkeypatch, operation):
    service = _Service()
    result_task = {
        "cancel": service.task,
        "retry": service.retry.return_value,
        "rerun": service.rerun_from_history.return_value,
    }[operation]
    expected_id = str(result_task.id)
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())

    async def expire_rows_after_dispatch(*_args, **_kwargs):
        result_task.__dict__.clear()

    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", expire_rows_after_dispatch)
    job_id = str(uuid.uuid4())
    task_id = str(service.task.id)
    user = _user("editor")

    if operation == "cancel":
        result = await routes_jobs.cancel_canvas_task_route(job_id, task_id, object(), user)
    elif operation == "retry":
        result = await routes_jobs.retry_canvas_task_route(
            job_id,
            task_id,
            CanvasTaskRetryRequest(client_request_id="retry-expire"),
            object(),
            user,
        )
    else:
        result = await routes_jobs.rerun_canvas_task_from_history(
            job_id,
            task_id,
            CanvasTaskRetryRequest(client_request_id="rerun-expire"),
            object(),
            user,
        )

    assert result["id"] == expected_id


async def test_viewer_can_list_and_detail_but_not_write(monkeypatch):
    service = _Service()
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)

    async def authorize(_session, _job_id, user, *, write=False, **_kwargs):
        if write and user.role == "viewer":
            raise HTTPException(status_code=404, detail="job not found")

    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    user = _user("viewer")
    job_id = str(uuid.uuid4())
    listed = await routes_jobs.list_canvas_tasks(job_id, object(), user)
    detail = await routes_jobs.get_canvas_task(job_id, str(service.task.id), object(), user)
    assert listed["tasks"][0]["id"] == detail["id"]
    with pytest.raises(HTTPException) as caught:
        await routes_jobs.cancel_canvas_task_route(job_id, str(service.task.id), object(), user)
    assert caught.value.status_code == 404


async def test_retry_requires_client_request_and_returns_linked_task(monkeypatch):
    service = _Service()
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())
    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", AsyncMock())
    result = await routes_jobs.retry_canvas_task_route(
        str(uuid.uuid4()),
        str(service.task.id),
        CanvasTaskRetryRequest(client_request_id="retry-1"),
        object(),
        _user("editor"),
    )
    assert result["id"] != str(service.task.id)
    assert service.retry.await_args.kwargs["client_request_id"] == "retry-1"


async def test_history_restore_and_rerun_are_write_authorized(monkeypatch):
    service = _Service()
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", AsyncMock())
    job_id = str(uuid.uuid4())
    task_id = str(service.task.id)
    user = _user("editor")

    restored = await routes_jobs.restore_canvas_task_result(job_id, task_id, object(), user)
    rerun = await routes_jobs.rerun_canvas_task_from_history(
        job_id,
        task_id,
        CanvasTaskRetryRequest(client_request_id="history-1"),
        object(),
        user,
    )

    assert restored["node_patch"]["status"] == "success"
    assert rerun["status"] == "pending"
    assert all(call.kwargs["write"] is True for call in authorize.await_args_list)


@pytest.mark.parametrize("operation", ["list", "detail", "enqueue", "cancel", "retry"])
async def test_cross_project_canvas_task_routes_return_404_before_service(monkeypatch, operation):
    service = _Service()
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)

    async def deny(*_args, **_kwargs):
        raise HTTPException(status_code=404, detail="job not found")

    monkeypatch.setattr(routes_jobs, "get_authorized_job", deny)
    job_id = str(uuid.uuid4())
    task_id = str(service.task.id)
    with pytest.raises(HTTPException) as caught:
        if operation == "list":
            await routes_jobs.list_canvas_tasks(job_id, object(), _user("viewer"))
        elif operation == "detail":
            await routes_jobs.get_canvas_task(job_id, task_id, object(), _user("viewer"))
        elif operation == "enqueue":
            await routes_jobs.create_canvas_tasks(
                job_id,
                CanvasTaskCreateRequest(node_ids=["node-a"], client_request_id="request"),
                object(),
                _user(),
            )
        elif operation == "cancel":
            await routes_jobs.cancel_canvas_task_route(job_id, task_id, object(), _user())
        else:
            await routes_jobs.retry_canvas_task_route(
                job_id,
                task_id,
                CanvasTaskRetryRequest(client_request_id="retry"),
                object(),
                _user(),
            )
    assert caught.value.status_code == 404
    service.enqueue_nodes.assert_not_awaited()
    service.cancel.assert_not_awaited()
    service.retry.assert_not_awaited()


@pytest.mark.parametrize("terminal", [False, True])
async def test_legacy_run_enqueues_worker_task_and_keeps_response_shape(monkeypatch, terminal):
    job_id = uuid.uuid4()
    task = _task(status="success" if terminal else "pending")
    task.output_json = {
        "message": "done",
        "artifact_ids": ["artifact-1"],
        "node_patch": {"id": "node-a"},
    }
    service = SimpleNamespace(
        enqueue_explicit=AsyncMock(return_value=task),
        get=AsyncMock(return_value=task),
    )
    graph = {
        "nodes": [{"id": "node-a", "kind": "gen_image", "variantCount": 1}],
        "edges": [],
        "revision": 1,
    }
    canvas = SimpleNamespace(get_graph=AsyncMock(return_value=graph))
    job = SimpleNamespace(
        id=job_id,
        meta={"work_mode": "free"},
        product_brief={},
        current_version=1,
        duration_sec=8,
    )
    session = SimpleNamespace(get=AsyncMock(return_value=None), expire_all=lambda: None)
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", lambda _session: service)
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(routes_jobs, "ensure_uris_access", AsyncMock())
    expected_task_id = str(task.id)

    async def dispatch_and_expire(*_args, **_kwargs):
        if not terminal:
            task.__dict__.clear()

    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", dispatch_and_expire)
    monkeypatch.setattr(
        routes_jobs,
        "provider_runtime_snapshot",
        lambda: {"image": {"provider": "minimax", "model": "image-01", "config_version": 1}},
    )
    monkeypatch.setattr(routes_jobs, "get_provider_override", lambda *_args: None)
    monkeypatch.setattr(routes_jobs, "LEGACY_RUN_WAIT_SECONDS", 1 if terminal else 0)

    response = await routes_jobs.run_free_node(
        str(job_id),
        FreeNodeRunRequest(node_id="node-a", kind="gen_image", prompt="画一张图"),
        session,
        _user(),
    )

    service.enqueue_explicit.assert_awaited_once()
    if terminal:
        assert response.ok is True
        assert response.artifact_ids == ["artifact-1"]
    else:
        assert isinstance(response, JSONResponse)
        assert response.status_code == 202
        assert expected_task_id.encode() in response.body
