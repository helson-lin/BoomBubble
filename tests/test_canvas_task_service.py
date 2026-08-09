import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.sql.dml import Update

from boombuble.config import Settings
from boombuble.db.models import Artifact, JobTask, JobTaskAttempt
from boombuble.orchestrator import canvas_tasks
from boombuble.orchestrator.canvas_tasks import CanvasTaskService, canvas_task_out
from boombuble.orchestrator.node_execution import NodeExecutionRequest, NodeExecutionResult
from boombuble.schemas.enums import TaskStatus


class _Session:
    def __init__(self, scalars=(), *, job=None, downstream=(), scalar_lists=()):
        self.scalar_values = list(scalars)
        self.scalar_lists = list(scalar_lists)
        self.job = job
        self.downstream = list(downstream)
        self.added = []
        self.executed = []
        self.commits = 0
        self.rollbacks = 0

    async def scalar(self, _statement):
        return self.scalar_values.pop(0) if self.scalar_values else None

    async def scalars(self, _statement):
        value = self.scalar_lists.pop(0) if self.scalar_lists else []
        if callable(value):
            value = value()
        return SimpleNamespace(all=lambda: value)

    async def get(self, _model, _key):
        return self.job

    async def execute(self, statement):
        self.executed.append(statement)
        if isinstance(statement, Update):
            values = {
                getattr(key, "key", str(key)): getattr(value, "value", value)
                for key, value in statement._values.items()
            }
            for task in self.downstream:
                task.status = values.get("status", task.status)
                task.stage = values.get("stage", task.stage)
                task.error_message = values.get("error_message", task.error_message)
                task.ended_at = values.get("ended_at", task.ended_at)
        return SimpleNamespace()

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        for value in self.added:
            if isinstance(value, Artifact) and value.id is None:
                value.id = uuid.uuid4()

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def refresh(self, _value):
        return None


def _task(**overrides):
    values = {
        "id": uuid.uuid4(),
        "job_id": uuid.uuid4(),
        "task_name": "canvas:test",
        "agent_name": "canvas_worker",
        "source": "manual",
        "node_id": "node",
        "kind": "text",
        "batch_id": uuid.uuid4(),
        "batch_sequence": 0,
        "run_scope": "selected",
        "client_request_id": uuid.uuid4().hex,
        "status": TaskStatus.PENDING.value,
        "version": 1,
        "input_json": NodeExecutionRequest(
            job_id=str(uuid.uuid4()), node_id="node", kind="text", content="old"
        ).model_dump(mode="json"),
        "output_json": {},
        "progress": 0,
        "stage": "queued",
        "queued_at": datetime.now(UTC),
    }
    values.update(overrides)
    return JobTask(**values)


async def test_canvas_task_job_lock_order_is_project_then_job():
    job_id = uuid.uuid4()
    project_id = uuid.uuid4()
    job = SimpleNamespace(
        id=job_id,
        project_id=project_id,
        meta={"work_mode": "free"},
    )
    calls: list[tuple[str, str]] = []

    class Session:
        async def scalar(self, statement):
            calls.append(("scalar", str(statement)))
            return project_id if len(calls) == 1 else job

        async def execute(self, statement):
            calls.append(("execute", str(statement)))
            return SimpleNamespace()

    assert await CanvasTaskService(Session())._locked_job(job_id) is job
    assert "FOR UPDATE" not in calls[0][1]
    assert "projects" in calls[1][1] and "FOR UPDATE" in calls[1][1]
    assert "video_jobs" in calls[2][1] and "FOR UPDATE" in calls[2][1]


@pytest.mark.parametrize("kind", ["gen_image", "gen_video", "text", "tts"])
def test_graph_orchestration_builds_the_shared_execution_snapshot(kind):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        current_version=3,
        meta={"image_model": "image-default", "video_model": "video-default"},
        product_brief={"product_name": "demo"},
    )
    node = {
        "id": "target",
        "kind": kind,
        "prompt": "prompt",
        "content": "正文",
        "model": "chosen-model",
        "modelProvider": "minimax",
        "provider": "tencent",
        "voice": "voice-1",
        "durationSec": 8,
        "aspectRatio": "9:16",
        "imageSize": "1440x2560",
        "videoResolution": "1080p",
        "videoMode": "reference",
        "cameraControl": {"type": "pan"},
        "variantCount": 2,
        "referenceUris": ["file:///reference.png"],
    }
    graph = {
        "nodes": [
            {"id": "parent", "outputUri": "file:///parent.png", "content": "上游正文"},
            node,
        ],
        "edges": [{"id": "e", "from": "parent", "to": "target"}],
        "styleLock": "写实",
    }

    request = CanvasTaskService.request_from_node(job=job, graph=graph, node=node)

    assert request.kind == kind
    assert request.node_id == "target"
    assert request.parent_uris == ["file:///parent.png", "file:///reference.png"]
    assert request.model == "chosen-model"
    assert request.variant_count == 2
    if kind == "text":
        assert request.content == "正文"
    if kind == "tts":
        assert request.provider == "tencent"
        assert request.voice == "voice-1"


@pytest.mark.parametrize(
    ("kind", "expected_model"),
    [
        ("gen_image", "image-default"),
        ("gen_video", "video-default"),
        ("text", None),
        ("tts", None),
    ],
)
def test_graph_orchestration_does_not_leak_media_defaults_into_text_or_tts(kind, expected_model):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        current_version=1,
        meta={"image_model": "image-default", "video_model": "video-default"},
        product_brief={},
    )
    node = {"id": "target", "kind": kind, "prompt": "prompt"}

    request = CanvasTaskService.request_from_node(
        job=job,
        graph={"nodes": [node], "edges": []},
        node=node,
    )

    assert request.model == expected_model


@pytest.mark.parametrize("kind", ["image_asset", "video_asset"])
def test_uploaded_media_nodes_cannot_become_execution_requests(kind):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        current_version=1,
        meta={},
        product_brief={},
    )
    node = {"id": "source", "kind": kind, "outputUri": "file:///uploads/source"}

    with pytest.raises(ValueError, match="素材节点仅作为输入或输出，不能直接运行"):
        CanvasTaskService.request_from_node(
            job=job,
            graph={"nodes": [node], "edges": []},
            node=node,
        )


def test_activity_contract_is_stable_and_truthful():
    now = datetime.now(UTC)
    task = SimpleNamespace(
        id=uuid.uuid4(),
        source="manual",
        node_id="node",
        kind="gen_image",
        batch_id=uuid.uuid4(),
        batch_sequence=0,
        run_scope="selected",
        status="running",
        progress=35,
        stage="provider",
        created_at=now,
        started_at=now,
        ended_at=None,
        cancel_requested_at=None,
        cancellation_mode=None,
        retry_of_task_id=None,
        error_message=None,
        output_json={},
    )
    task.__dict__["attempts"] = []

    output = canvas_task_out(task)

    assert output["cancellable"] is True
    assert output["retryable"] is False
    assert output["finished_at"] is None
    assert output["progress"] == 35


async def test_identical_patch_completion_commits_all_state(monkeypatch):
    task = _task(status="running", lease_token="lease")
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    next_task = _task(
        job_id=task.job_id,
        batch_id=task.batch_id,
        batch_sequence=1,
        status="pending",
    )
    job = SimpleNamespace(id=task.job_id, current_version=4)
    session = _Session([task, attempt, next_task], job=job)
    upsert = AsyncMock(return_value={"revision": 4, "unchanged": True})
    dispatch = AsyncMock()
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(upsert_node=upsert),
    )
    monkeypatch.setattr(canvas_tasks, "register_artifact_asset", AsyncMock())
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    result = NodeExecutionResult(
        kind="text",
        output={"text": "same"},
        node_patch={"id": "node", "kind": "text", "status": "success", "content": "same"},
        artifacts=[{"artifact_type": "audio", "uri": "s3://result.mp3"}],
    )

    assert await CanvasTaskService(session).complete(task.id, "lease", result) is True

    assert session.commits == 1
    assert task.status == "success"
    assert attempt.status == "success"
    assert len([row for row in session.added if isinstance(row, Artifact)]) == 1
    dispatch.assert_awaited_once_with(session, next_task.id, redelivery=True)
    upsert.assert_awaited_once()
    assert upsert.await_args.kwargs["reason"] == "generation_result"


async def test_stale_lease_completion_rejects_every_mutation(monkeypatch):
    task = _task(status="running", lease_token="new-lease")
    session = _Session([task])
    upsert = AsyncMock()
    dispatch = AsyncMock()
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(upsert_node=upsert),
    )
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)

    committed = await CanvasTaskService(session).complete(
        task.id,
        "stale-lease",
        NodeExecutionResult(kind="text", output={}, node_patch={"id": "node"}),
    )

    assert committed is False
    assert session.rollbacks == 1
    assert not session.added
    upsert.assert_not_awaited()
    dispatch.assert_not_awaited()


async def test_restore_historical_result_never_executes_provider(monkeypatch):
    task = _task(
        status="success",
        output_json={
            "node_patch": {
                "id": "node",
                "kind": "text",
                "status": "success",
                "content": "历史正文",
                "runHistory": [{"id": "old-run"}],
            }
        },
    )
    session = _Session([task])
    canvas = SimpleNamespace(
        get_graph=AsyncMock(
            return_value={
                "nodes": [
                    {
                        "id": "node",
                        "kind": "text",
                        "content": "当前正文",
                        "runHistory": [{"id": "new-run"}],
                    }
                ]
            }
        ),
        upsert_node=AsyncMock(),
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)

    patch = await CanvasTaskService(session).restore_result(task.job_id, task.id)

    assert patch["content"] == "历史正文"
    assert patch["restoredFromTaskId"] == str(task.id)
    assert [item["id"] for item in patch["runHistory"]] == ["new-run", "old-run"]
    canvas.upsert_node.assert_awaited_once()
    assert canvas.upsert_node.await_args.kwargs["reason"] == "history_restore"
    assert session.commits == 1


async def test_rerun_from_history_clones_snapshot_and_preserves_original(monkeypatch):
    original = _task(
        status="success",
        input_json={
            **NodeExecutionRequest(
                job_id=str(uuid.uuid4()),
                node_id="node",
                kind="gen_image",
                prompt="历史提示词",
                model="image-v1",
            ).model_dump(mode="json"),
            "force": False,
            "input_fingerprint": "old-fingerprint",
            "snapshot": {"schema_version": 1},
        },
    )
    job = SimpleNamespace(
        id=original.job_id,
        project_id=uuid.uuid4(),
        meta={"work_mode": "free"},
    )
    created = _task(
        job_id=original.job_id,
        node_id="node",
        kind="gen_image",
        status="pending",
    )
    session = _Session([original, None, job.project_id, job])
    service = CanvasTaskService(session)
    service.enqueue_requests = AsyncMock(return_value=(created.batch_id, [created]))

    result = await service.rerun_from_history(
        original.job_id,
        original.id,
        client_request_id="history-rerun-1",
        created_by_user_id=uuid.uuid4(),
    )

    request = service.enqueue_requests.await_args.args[1][0]
    assert request.prompt == "历史提示词"
    assert request.model == "image-v1"
    assert service.enqueue_requests.await_args.kwargs["force"] is True
    assert result is created
    assert service.enqueue_requests.await_args.kwargs["retry_of_task_id"] == original.id
    assert original.status == "success"


async def test_rate_limit_failure_requeues_with_bounded_backoff(monkeypatch):
    task = _task(status="running", lease_token="lease", retry_count=0)
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    session = _Session([task, attempt])
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)

    committed = await CanvasTaskService(session).fail(
        task.id,
        "lease",
        "HTTP 429 too many requests",
        diagnostics={
            "error_code": "rate_limited",
            "error_category": "rate_limit",
            "retryable": True,
            "auto_retry": True,
            "user_message": "稍后自动重试",
        },
    )

    assert committed is True
    assert task.status == "pending"
    assert task.stage == "retry_wait"
    assert task.retry_count == 1
    assert attempt.status == "failed"
    dispatch.assert_awaited_once_with(
        session,
        task.id,
        redelivery=True,
        delay_seconds=2,
    )


async def test_ambiguous_timeout_is_not_automatically_replayed(monkeypatch):
    task = _task(status="running", lease_token="lease", retry_count=0)
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    session = _Session([task, attempt], downstream=[])
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)

    await CanvasTaskService(session).fail(
        task.id,
        "lease",
        "provider timeout",
        diagnostics={
            "error_code": "provider_timeout",
            "error_category": "timeout",
            "retryable": True,
            "auto_retry": False,
            "user_message": "结果状态可能不确定",
        },
    )

    assert task.status == "failed"
    assert task.output_json["error_code"] == "provider_timeout"
    assert task.output_json["retryable"] is True
    dispatch.assert_not_awaited()


async def test_project_lock_enforces_two_running_tasks_for_n_plus_one(monkeypatch):
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )
    project_id = uuid.uuid4()
    claimed = []
    for running in (0, 1, 2):
        task = _task(batch_id=None, batch_sequence=0)
        job = SimpleNamespace(id=task.job_id, project_id=project_id)
        session = _Session([task, running, 0], job=job)
        result = await CanvasTaskService(session).claim(task.id, "worker")
        claimed.append(result)
        assert session.executed, "claim must take the project row lock before counting"
        assert session.executed[0]._for_update_arg is not None
    assert [item is not None for item in claimed] == [True, True, False]


async def test_fifo_blocks_then_advances_and_failure_converges_downstream(monkeypatch):
    task = _task(batch_sequence=1)
    prior = _task(job_id=task.job_id, batch_id=task.batch_id, batch_sequence=0, status="pending")
    assert await CanvasTaskService(_Session([task, prior])).claim(task.id) is None

    prior.status = "success"
    job = SimpleNamespace(
        id=task.job_id,
        project_id=uuid.uuid4(),
        meta={},
        product_brief={},
        current_version=1,
    )
    graph = {"nodes": [{"id": task.node_id, "kind": "text", "content": "正文"}], "edges": []}
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(get_graph=AsyncMock(return_value=graph)),
    )
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )
    advanced = await CanvasTaskService(_Session([task, prior, 0, 0], job=job)).claim(task.id)
    assert advanced is task
    assert task.status == "running"

    downstream = _task(job_id=task.job_id, batch_id=task.batch_id, batch_sequence=2)
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    session = _Session([task, attempt], downstream=[downstream])
    assert await CanvasTaskService(session).fail(task.id, task.lease_token, "provider failed")
    assert downstream.status == "skipped"
    assert downstream.stage == "skipped"


@pytest.mark.parametrize("initial_status", ["pending", "running"])
async def test_cancel_replay_has_no_artifact_or_node_mutation(monkeypatch, initial_status):
    task = _task(
        status=initial_status,
        lease_token="lease" if initial_status == "running" else None,
    )
    attempt = (
        JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
        if initial_status == "running"
        else None
    )
    session = _Session([attempt, None])
    service = CanvasTaskService(session)
    service.get = AsyncMock(return_value=task)
    dispatch = AsyncMock()
    upsert = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(upsert_node=upsert),
    )

    assert await service.cancel(task.job_id, task.id) is task
    assert await service.cancel(task.job_id, task.id) is task

    assert task.status == "cancelled"
    assert task.cancellation_mode == "logical"
    dispatch.assert_awaited_once()
    assert not [row for row in session.added if isinstance(row, Artifact)]
    upsert.assert_not_awaited()


@pytest.mark.parametrize("attempt_no, expected", [(1, "pending"), (3, "failed")])
async def test_expired_recovery_redelivers_once_and_caps_attempts(
    monkeypatch, attempt_no, expected
):
    task = _task(status="running", lease_token="lease")
    downstream = _task(
        job_id=task.job_id,
        batch_id=task.batch_id,
        batch_sequence=1,
        status="pending",
    )
    attempt = JobTaskAttempt(
        task_id=task.id,
        attempt_no=attempt_no,
        status="running",
        lease_expires_at=datetime(2000, 1, 1, tzinfo=UTC),
    )
    session = _Session([task, attempt, task], downstream=[downstream])
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_task_max_attempts=3),
    )
    service = CanvasTaskService(session)

    assert await service.recover_expired(task.id) == expected
    assert await service.recover_expired(task.id) is None
    assert task.status == expected
    assert dispatch.await_count == (1 if expected == "pending" else 0)
    if expected == "failed":
        assert downstream.status == "skipped"
        assert downstream.stage == "skipped"
        assert downstream.ended_at is not None
        assert await CanvasTaskService(_Session([downstream])).claim(downstream.id) is None
    else:
        assert downstream.status == "pending"


async def test_batch_and_retry_requests_are_idempotent_with_one_outbox_each(monkeypatch):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    graph = {
        "nodes": [
            {"id": "one", "kind": "text", "content": "一"},
            {"id": "two", "kind": "text", "content": "二"},
        ],
        "edges": [],
    }
    session = _Session(
        [job.project_id, job, job.project_id, job],
        scalar_lists=[
            [],
            [],
            lambda: [row for row in session.added if isinstance(row, JobTask)],
        ],
    )
    canvas = SimpleNamespace(get_graph=AsyncMock(return_value=graph))
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    service = CanvasTaskService(session)

    first_batch, first = await service.enqueue_nodes(
        job.id,
        ["one", "two"],
        scope="downstream",
        force=False,
        client_request_id="batch-request",
        created_by_user_id=None,
    )
    replay_batch, replay = await service.enqueue_nodes(
        job.id,
        ["one", "two"],
        scope="downstream",
        force=False,
        client_request_id="batch-request",
        created_by_user_id=None,
    )

    assert replay_batch == first_batch
    assert [task.id for task in replay] == [task.id for task in first]
    assert dispatch.await_count == 2
    assert session.commits == 1

    original = _task(status="failed")
    retry_session = _Session([None])
    retry_service = CanvasTaskService(retry_session)
    retry_service.get = AsyncMock(return_value=original)
    retry_dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", retry_dispatch)
    created = await retry_service.retry(
        original.job_id,
        original.id,
        client_request_id="retry-request",
        created_by_user_id=None,
    )
    retry_session.scalar_values.append(created)
    replayed = await retry_service.retry(
        original.job_id,
        original.id,
        client_request_id="retry-request",
        created_by_user_id=None,
    )
    assert replayed is created
    assert retry_dispatch.await_count == 1
    assert retry_session.commits == 1


async def test_same_snapshot_reuses_completed_task_without_dispatch(monkeypatch):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    session = _Session(
        scalar_lists=[[], lambda: [row for row in session.added if isinstance(row, JobTask)]]
    )
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    service = CanvasTaskService(session)
    request = NodeExecutionRequest(
        job_id=str(job.id), node_id="node", kind="text", content="same input"
    )
    _, first = await service.enqueue_requests(
        job,
        [request],
        scope="selected",
        force=False,
        client_request_id="first",
        created_by_user_id=None,
        source="manual",
    )
    first[0].status = TaskStatus.SUCCESS.value
    _, replay = await service.enqueue_requests(
        job,
        [request],
        scope="selected",
        force=False,
        client_request_id="second",
        created_by_user_id=None,
        source="manual",
    )
    assert replay[0].id == first[0].id
    assert dispatch.await_count == 1


@pytest.mark.parametrize("active_status", [TaskStatus.PENDING.value, TaskStatus.RUNNING.value])
async def test_same_snapshot_reuses_active_task_without_duplicate_dispatch(
    monkeypatch, active_status
):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "agent"},
        product_brief={},
    )
    session = _Session(
        scalar_lists=[[], lambda: [row for row in session.added if isinstance(row, JobTask)]]
    )
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    service = CanvasTaskService(session)
    request = NodeExecutionRequest(
        job_id=str(job.id), node_id="paid-node", kind="gen_image", prompt="same input"
    )

    _, first = await service.enqueue_requests(
        job,
        [request],
        scope="selected",
        force=False,
        client_request_id="agent-first",
        created_by_user_id=None,
        source="agent",
    )
    first[0].status = active_status
    _, replay = await service.enqueue_requests(
        job,
        [request],
        scope="selected",
        force=False,
        client_request_id="agent-retry",
        created_by_user_id=None,
        source="agent",
    )

    assert replay[0].id == first[0].id
    assert len([row for row in session.added if isinstance(row, JobTask)]) == 1
    assert dispatch.await_count == 1


def test_canvas_runtime_defaults():
    settings = Settings(_env_file=None)
    assert settings.canvas_project_concurrency == 2
    assert settings.canvas_task_max_attempts == 3
    assert settings.react_max_media_runs == 4
    assert settings.react_cost_confirmation_cny == 5.0
    assert settings.react_run_lease_sec == 3600
