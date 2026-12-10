import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.sql.dml import Update

from boombuble.agents.media_usage import MEDIA_RESERVATION_KEY, build_media_reservation
from boombuble.config import Settings
from boombuble.db.models import Artifact, JobTask, JobTaskAttempt
from boombuble.orchestrator import canvas_tasks
from boombuble.orchestrator.canvas_tasks import (
    CanvasTaskService,
    _dependency_spec,
    _refresh_request_dependencies,
    canvas_task_out,
    resolve_execution_scope,
)
from boombuble.orchestrator.node_execution import NodeExecutionRequest, NodeExecutionResult
from boombuble.orchestrator.run_snapshot import build_run_snapshot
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
                task.output_json = values.get("output_json", task.output_json)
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


def test_graph_orchestration_reads_preview_url_from_upstream_image():
    job = SimpleNamespace(
        id=uuid.uuid4(),
        current_version=1,
        meta={},
        product_brief={},
    )
    node = {"id": "video", "kind": "gen_video", "prompt": "镜头推进"}
    graph = {
        "nodes": [
            {
                "id": "image",
                "kind": "gen_image",
                "status": "success",
                "previewUrl": "/api/v1/media?uri=file%3A%2F%2F%2Fgenerated.png",
            },
            node,
        ],
        "edges": [{"id": "e", "from": "image", "to": "video"}],
    }

    request = CanvasTaskService.request_from_node(job=job, graph=graph, node=node)

    assert request.parent_uris == ["file:///generated.png"]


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


def test_variant_experiment_receives_every_real_upstream_variant_with_provenance():
    job = SimpleNamespace(
        id=uuid.uuid4(),
        current_version=1,
        meta={},
        product_brief={},
    )
    parent = {
        "id": "video",
        "kind": "gen_video",
        "outputUri": "file:///selected.mp4",
        "selectedVariantId": "variant-a",
        "variants": [
            {
                "id": "variant-a",
                "outputUri": "file:///a.mp4",
                "artifactId": "artifact-a",
            },
            {
                "id": "variant-b",
                "outputUri": "file:///b.mp4",
                "artifactId": "artifact-b",
            },
        ],
    }
    experiment = {"id": "experiment", "kind": "variant_experiment"}
    graph = {
        "nodes": [parent, experiment],
        "edges": [
            {
                "id": "video-experiment",
                "from": "video",
                "to": "experiment",
                "toPort": "video",
            }
        ],
    }

    request = CanvasTaskService.request_from_node(
        job=job,
        graph=graph,
        node=experiment,
    )

    assert request.parent_uris == ["file:///a.mp4", "file:///b.mp4"]
    assert request.parent_artifact_ids == ["artifact-a", "artifact-b"]
    assert request.input_media == [
        {
            "uri": "file:///a.mp4",
            "port": "video",
            "kind": "gen_video",
            "node_id": "video",
            "variant_id": "variant-a",
            "artifact_id": "artifact-a",
        },
        {
            "uri": "file:///b.mp4",
            "port": "video",
            "kind": "gen_video",
            "node_id": "video",
            "variant_id": "variant-b",
            "artifact_id": "artifact-b",
        },
    ]


def test_server_execution_scope_orders_authoritative_graph_and_rejects_forgery():
    graph = {
        "nodes": [
            {
                "id": "copy",
                "kind": "text",
                "content": "正文",
                "status": "success",
            },
            {"id": "image", "kind": "gen_image", "prompt": "产品图"},
            {
                "id": "video",
                "kind": "gen_video",
                "prompt": "运镜",
                "locked": True,
                "status": "success",
                "outputUri": "file:///video.mp4",
            },
            {"id": "other", "kind": "text", "content": "另一分支"},
        ],
        "edges": [
            {"id": "copy-image", "from": "copy", "to": "image"},
            {"id": "image-video", "from": "image", "to": "video"},
        ],
    }

    assert resolve_execution_scope(graph, "all", ["image", "copy", "other"]) == [
        "copy",
        "image",
        "other",
    ]
    assert resolve_execution_scope(
        graph,
        "downstream",
        ["copy", "image"],
        root_node_ids=["copy"],
    ) == [
        "copy",
        "image",
    ]
    with pytest.raises(ValueError, match="does not match"):
        resolve_execution_scope(
            graph,
            "downstream",
            ["copy", "image", "other"],
            root_node_ids=["copy"],
        )
    with pytest.raises(ValueError, match="does not match"):
        resolve_execution_scope(graph, "all", ["image"])
    with pytest.raises(ValueError, match="已锁定"):
        resolve_execution_scope(graph, "selected", ["video"])


def test_server_execution_scope_requires_usable_external_dependencies():
    graph = {
        "nodes": [
            {"id": "copy", "kind": "text", "title": "文本"},
            {"id": "image", "kind": "gen_image", "prompt": "产品图"},
        ],
        "edges": [{"id": "copy-image", "from": "copy", "to": "image"}],
    }

    with pytest.raises(ValueError, match="外部依赖"):
        resolve_execution_scope(graph, "selected", ["image"])


def test_authored_text_is_usable_for_selected_tts_without_running():
    graph = {
        "nodes": [
            {"id": "copy", "kind": "text", "title": "文本", "content": "旁白文案"},
            {"id": "tts", "kind": "tts", "title": "配音"},
        ],
        "edges": [{"id": "copy-tts", "from": "copy", "to": "tts"}],
    }

    assert resolve_execution_scope(graph, "selected", ["tts"]) == ["tts"]


def test_tts_prompt_comes_from_authored_text_parent():
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()),
        version=1,
        node_id="tts",
        kind="tts",
        prompt="",
    )
    refreshed = _refresh_request_dependencies(
        request,
        {
            "nodes": [
                {"id": "copy", "kind": "text", "prompt": "旁白文案"},
                {"id": "tts", "kind": "tts"},
            ],
            "edges": [],
        },
        {
            "incoming": [{"node_id": "copy", "port": "text"}],
            "prompt_from_upstream": True,
            "explicit_prompt": "",
        },
    )

    assert refreshed.prompt == "旁白文案"


def test_dependency_refresh_preserves_queued_configuration_and_pinned_provider():
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()),
        version=4,
        node_id="video",
        kind="gen_video",
        prompt="已确认提示词",
        parent_uris=["file:///old.png"],
        parent_artifact_ids=["old-artifact"],
        input_media=[{"uri": "file:///old.png", "node_id": "image"}],
        operation_config={"seed": 42},
        model="queued-model",
        provider="queued-provider",
        duration_sec=8,
        style_lock="已确认风格",
        variant_count=2,
    )
    orchestration = {
        "incoming": [{"node_id": "image", "port": "first_frame"}],
        "prompt_from_upstream": False,
        "explicit_prompt": "已确认提示词",
        "video_mode": "first_frame",
    }
    graph = {
        "nodes": [
            {
                "id": "image",
                "kind": "gen_image",
                "status": "success",
                "outputUri": "file:///new.png",
                "artifactIds": ["new-artifact"],
            },
            {
                "id": "video",
                "kind": "gen_video",
                "prompt": "等待期间被修改",
                "model": "edited-model",
                "durationSec": 20,
            },
        ],
        "edges": [],
    }

    refreshed = _refresh_request_dependencies(request, graph, orchestration)

    assert refreshed.parent_uris == ["file:///new.png"]
    assert refreshed.parent_artifact_ids == ["new-artifact"]
    assert refreshed.input_media == [
        {
            "uri": "file:///new.png",
            "port": "first_frame",
            "kind": "gen_image",
            "node_id": "image",
        }
    ]
    assert refreshed.prompt == "已确认提示词"
    assert refreshed.model == "queued-model"
    assert refreshed.provider == "queued-provider"
    assert refreshed.duration_sec == 8
    assert refreshed.style_lock == "已确认风格"
    assert refreshed.operation_config == {"seed": 42}
    pinned = {
        "name": "queued-provider",
        "capability": "video",
        "model": "queued-model",
        "config_version": 7,
        "config": {"workflow": "v7"},
    }
    snapshot = build_run_snapshot(refreshed, provider_snapshot=pinned)
    assert snapshot["provider"] == pinned
    assert snapshot["upstream"]["uris"] == ["file:///new.png"]


def test_subtitle_dependency_refresh_replaces_derived_content_only():
    original_node = {"id": "subtitle", "kind": "subtitle", "prompt": "", "content": ""}
    orchestration = _dependency_spec(
        {
            "nodes": [original_node],
            "edges": [{"from": "copy", "to": "subtitle", "toPort": "text"}],
        },
        original_node,
    )
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()),
        node_id="subtitle",
        kind="subtitle",
        prompt="旧正文",
        content="旧正文",
    )
    graph = {
        "nodes": [
            {"id": "copy", "kind": "text", "content": "新正文"},
            {"id": "subtitle", "kind": "subtitle", "content": "等待期间被修改"},
        ]
    }

    refreshed = _refresh_request_dependencies(request, graph, orchestration)

    assert orchestration["content_from_upstream"] is True
    assert refreshed.prompt == "新正文"
    assert refreshed.content == "新正文"

    explicit = {"id": "subtitle", "kind": "subtitle", "content": "固定字幕"}
    explicit_spec = _dependency_spec(
        {
            "nodes": [explicit],
            "edges": [{"from": "copy", "to": "subtitle", "toPort": "text"}],
        },
        explicit,
    )
    explicit_request = request.model_copy(update={"prompt": "", "content": "固定字幕"})
    assert (
        _refresh_request_dependencies(explicit_request, graph, explicit_spec).content == "固定字幕"
    )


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
    apply_result = AsyncMock(
        return_value={
            "status": "applied",
            "revision": 4,
            "patch": {
                "id": "node",
                "kind": "text",
                "status": "success",
                "content": "same",
            },
        }
    )
    dispatch = AsyncMock()
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(apply_task_result=apply_result),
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
    apply_result.assert_awaited_once()
    assert apply_result.await_args.args[:3] == (task.job_id, "node", task.id)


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
        restore_task_result=AsyncMock(
            return_value={
                "status": "applied",
                "patch": {
                    "id": "node",
                    "kind": "text",
                    "content": "历史正文",
                    "restoredFromTaskId": str(task.id),
                    "runHistory": [{"id": "new-run"}, {"id": "old-run"}],
                },
            }
        )
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)

    patch = await CanvasTaskService(session).restore_result(task.job_id, task.id)

    assert patch["content"] == "历史正文"
    assert patch["restoredFromTaskId"] == str(task.id)
    assert [item["id"] for item in patch["runHistory"]] == ["new-run", "old-run"]
    canvas.restore_task_result.assert_awaited_once()
    assert session.commits == 1


async def test_rerun_from_history_clones_snapshot_and_preserves_original(monkeypatch):
    original_provider_snapshot = {
        "name": "volcengine",
        "capability": "image",
        "model": "image-v1",
        "config_version": 7,
        "base_url": "https://queued.example/v3",
        "config": {"region": "cn"},
    }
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
            "snapshot": {
                "schema_version": 1,
                "provider": original_provider_snapshot,
            },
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
    assert service.enqueue_requests.await_args.kwargs["provider_snapshots"] == [
        original_provider_snapshot
    ]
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


async def test_pre_provider_failure_records_explicit_zero_cost():
    task = _task(status="running", lease_token="lease", retry_count=0)
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    session = _Session([task, attempt], downstream=[])

    committed = await CanvasTaskService(session).fail(
        task.id,
        "lease",
        "media access revoked",
        diagnostics={
            "error_code": "media_access_revoked",
            "provider_invoked": False,
            # The service owns this invariant instead of trusting a caller's amount.
            "cost_cny": 99.0,
        },
    )

    assert committed is True
    assert task.status == "failed"
    assert task.output_json["provider_invoked"] is False
    assert task.output_json["cost_cny"] == 0.0


async def test_project_lock_enforces_two_running_tasks_for_n_plus_one(monkeypatch):
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(mark_task_running=AsyncMock(return_value="applied")),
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
    canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        mark_task_running=AsyncMock(return_value="applied"),
        release_task_fence=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )
    advanced = await CanvasTaskService(_Session([task, prior, None, None, 0, 0], job=job)).claim(
        task.id
    )
    assert advanced is task
    assert task.status == "running"

    downstream = _task(job_id=task.job_id, batch_id=task.batch_id, batch_sequence=2)
    attempt = JobTaskAttempt(task_id=task.id, attempt_no=1, status="running")
    session = _Session([task, attempt], downstream=[downstream])
    assert await CanvasTaskService(session).fail(task.id, task.lease_token, "provider failed")
    assert downstream.status == "skipped"
    assert downstream.stage == "skipped"


async def test_finalized_sequence_snapshot_is_not_refreshed_on_retry(monkeypatch):
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()),
        node_id="video",
        kind="gen_video",
        prompt="已确认提示词",
        provider="queued-provider",
        model="queued-model",
        parent_uris=["file:///final-parent.png"],
    )
    pinned = {
        "name": "queued-provider",
        "capability": "video",
        "model": "queued-model",
        "config_version": 9,
        "config": {"workflow": "v9"},
    }
    snapshot = build_run_snapshot(request, provider_snapshot=pinned)
    task = _task(
        job_id=uuid.UUID(request.job_id),
        node_id="video",
        kind="gen_video",
        batch_sequence=1,
        input_json={
            **request.model_dump(mode="json"),
            "snapshot": snapshot,
            "input_fingerprint": snapshot["input_fingerprint"],
            "orchestration": {
                "dependencies_resolved": True,
                "incoming": [{"node_id": "image", "port": "first_frame"}],
            },
        },
    )
    predecessor = _task(
        job_id=task.job_id,
        batch_id=task.batch_id,
        batch_sequence=0,
        status=TaskStatus.SUCCESS.value,
    )
    job = SimpleNamespace(id=task.job_id, project_id=uuid.uuid4())
    session = _Session([task, predecessor, None, None, 0, 0], job=job)
    canvas = SimpleNamespace(
        get_graph=AsyncMock(),
        mark_task_running=AsyncMock(return_value="applied"),
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )

    claimed = await CanvasTaskService(session).claim(task.id)

    assert claimed is task
    canvas.get_graph.assert_not_awaited()
    assert task.input_json["snapshot"] == snapshot
    assert task.input_json["input_fingerprint"] == snapshot["input_fingerprint"]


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


async def test_manual_retry_clears_old_fence_and_can_claim(monkeypatch):
    original = _task(
        status=TaskStatus.FAILED.value,
        input_json={
            **NodeExecutionRequest(
                job_id=str(uuid.uuid4()),
                node_id="node",
                kind="text",
                content="retry",
            ).model_dump(mode="json"),
            "orchestration": {
                "dependencies_resolved": True,
                "run_fenced": True,
            },
        },
    )
    session = _Session([None])
    service = CanvasTaskService(session)
    service.get = AsyncMock(return_value=original)
    dispatch = AsyncMock()
    canvas = SimpleNamespace(mark_task_running=AsyncMock(return_value="applied"))
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )

    retried = await service.retry(
        original.job_id,
        original.id,
        client_request_id="manual-retry",
        created_by_user_id=None,
    )

    assert retried.input_json["orchestration"]["dependencies_resolved"] is False
    assert "run_fenced" not in retried.input_json["orchestration"]
    # Keep this task on the legacy compatibility path so this assertion
    # isolates new task ownership from node-binding behavior.
    retried.input_json["orchestration"]["dependencies_resolved"] = True
    session.job = SimpleNamespace(id=retried.job_id, project_id=uuid.uuid4())
    session.scalar_values.extend([retried, 0, 0])

    claimed = await service.claim(retried.id, "worker")

    assert claimed is retried
    assert retried.status == TaskStatus.RUNNING.value
    canvas.mark_task_running.assert_awaited_once()


async def test_first_claim_rejects_node_changed_after_enqueue(monkeypatch):
    old_graph = {
        "nodes": [
            {
                "id": "node",
                "kind": "text",
                "content": "same",
                "_executionId": "old-incarnation",
            }
        ],
        "edges": [],
    }
    new_graph = {
        "nodes": [
            {
                "id": "node",
                "kind": "text",
                "content": "same",
                "_executionId": "new-incarnation",
            }
        ],
        "edges": [],
    }
    expected = canvas_tasks.node_configuration_binding(
        old_graph["nodes"], old_graph["edges"], "node"
    )
    task = _task(
        batch_id=None,
        input_json={
            **NodeExecutionRequest(
                job_id=str(uuid.uuid4()),
                node_id="node",
                kind="text",
                content="same",
            ).model_dump(mode="json"),
            "orchestration": {
                "dependencies_resolved": True,
                "node_binding": expected,
            },
        },
    )
    session = _Session([task], job=SimpleNamespace(id=task.job_id, project_id=uuid.uuid4()))
    canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=new_graph),
        mark_task_running=AsyncMock(return_value="applied"),
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)

    claimed = await CanvasTaskService(session).claim(task.id, "worker")

    assert claimed is None
    assert task.status == TaskStatus.SKIPPED.value
    assert task.output_json["error_code"] == "canvas_node_stale"
    assert task.output_json["cost_cny"] == 0.0
    canvas.mark_task_running.assert_not_awaited()


@pytest.mark.parametrize("cached_indexes", [(), (0,), (1,), (0, 1)])
async def test_multi_node_cache_candidates_still_create_contiguous_current_batch_rows(
    monkeypatch, cached_indexes
):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    requests = [
        NodeExecutionRequest(
            job_id=str(job.id), node_id=f"node-{index}", kind="text", content=f"正文 {index}"
        )
        for index in range(2)
    ]
    candidates = []
    for index in cached_indexes:
        snapshot = build_run_snapshot(requests[index])
        candidates.append(
            _task(
                job_id=job.id,
                node_id=f"node-{index}",
                batch_id=uuid.uuid4(),
                batch_sequence=0,
                status=TaskStatus.SUCCESS.value,
                input_json={
                    **requests[index].model_dump(mode="json"),
                    "input_fingerprint": snapshot["input_fingerprint"],
                    "snapshot": snapshot,
                },
            )
        )
    session = _Session(scalar_lists=[candidates])
    dispatch = AsyncMock()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)

    batch_id, tasks = await CanvasTaskService(session).enqueue_requests(
        job,
        requests,
        scope="all",
        force=False,
        client_request_id="mixed-cache-batch",
        created_by_user_id=None,
        source="manual",
    )

    assert len(tasks) == 2
    assert [task.batch_sequence for task in tasks] == [0, 1]
    assert {task.batch_id for task in tasks} == {batch_id}
    assert all(task.id not in {candidate.id for candidate in candidates} for task in tasks)
    assert all(task.client_request_id == "mixed-cache-batch" for task in tasks)
    assert dispatch.await_count == 2


async def test_agent_enqueue_persists_immutable_media_reservation(monkeypatch):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "agent"},
        product_brief={},
    )
    session = _Session()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", AsyncMock())
    reservation = build_media_reservation(
        outputs=2,
        estimated_cost_cny=3.5,
        cost_unknown=False,
        rate_snapshot={"provider": "test", "version": 4},
    )

    _, tasks = await CanvasTaskService(session).enqueue_requests(
        job,
        [
            NodeExecutionRequest(
                job_id=str(job.id),
                node_id="image",
                kind="gen_image",
                prompt="portrait",
                variant_count=2,
            )
        ],
        scope="selected",
        force=False,
        client_request_id="agent-media-reservation",
        created_by_user_id=None,
        source="agent",
        agent_media_reservations=[reservation],
    )

    assert tasks[0].input_json[MEDIA_RESERVATION_KEY] == reservation


async def test_enqueue_persists_resolved_image_defaults(monkeypatch):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    session = _Session()
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", AsyncMock())
    settings = SimpleNamespace(volc_image_size="1234x2345")
    monkeypatch.setattr(
        "boombuble.orchestrator.run_snapshot.get_settings", lambda: settings
    )

    _, tasks = await CanvasTaskService(session).enqueue_requests(
        job,
        [
            NodeExecutionRequest(
                job_id=str(job.id),
                node_id="image",
                kind="gen_image",
                prompt="portrait",
                provider="volcengine",
                model="custom-image-model",
            )
        ],
        scope="selected",
        force=False,
        client_request_id="resolved-image-default",
        created_by_user_id=None,
        source="manual",
    )

    assert tasks[0].input_json["image_size"] == "1234x2345"
    assert tasks[0].input_json["snapshot"]["request"]["image_size"] == "1234x2345"


async def test_dependency_refresh_preserves_agent_media_reservation(monkeypatch):
    job_id = uuid.uuid4()
    reservation = build_media_reservation(
        outputs=2,
        estimated_cost_cny=3.5,
        cost_unknown=False,
    )
    request = NodeExecutionRequest(
        job_id=str(job_id),
        node_id="image",
        kind="gen_image",
        prompt="portrait",
        variant_count=2,
    )
    snapshot = build_run_snapshot(request)
    task = _task(
        job_id=job_id,
        node_id="image",
        kind="gen_image",
        batch_id=None,
        input_json={
            **request.model_dump(mode="json"),
            "snapshot": snapshot,
            "input_fingerprint": snapshot["input_fingerprint"],
            MEDIA_RESERVATION_KEY: reservation,
            "orchestration": {"dependencies_resolved": False, "incoming": []},
        },
    )
    session = _Session(
        [task, None, None, 0, 0],
        job=SimpleNamespace(id=job_id, project_id=uuid.uuid4()),
    )
    graph = {
        "nodes": [{"id": "image", "kind": "gen_image", "prompt": "edited later"}],
        "edges": [],
    }
    canvas = SimpleNamespace(
        get_graph=AsyncMock(return_value=graph),
        mark_task_running=AsyncMock(return_value="applied"),
    )
    monkeypatch.setattr(canvas_tasks, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(
        canvas_tasks,
        "get_settings",
        lambda: SimpleNamespace(canvas_project_concurrency=2),
    )

    claimed = await CanvasTaskService(session).claim(task.id)

    assert claimed is task
    assert task.input_json[MEDIA_RESERVATION_KEY] == reservation


async def test_skipped_downstream_records_explicit_zero_cost_evidence():
    batch_id = uuid.uuid4()
    parent = _task(batch_id=batch_id, batch_sequence=0, status=TaskStatus.FAILED.value)
    downstream = _task(
        batch_id=batch_id,
        batch_sequence=1,
        kind="gen_image",
        status=TaskStatus.PENDING.value,
        output_json={},
    )
    session = _Session(downstream=[downstream])

    await CanvasTaskService(session)._skip_downstream(parent, "blocked")

    assert downstream.status == TaskStatus.SKIPPED.value
    assert downstream.output_json == {"provider_invoked": False, "cost_cny": 0.0}


async def test_cache_hit_finalizes_current_batch_row_at_zero_cost_and_advances(monkeypatch):
    request = NodeExecutionRequest(
        job_id=str(uuid.uuid4()), node_id="node", kind="text", content="相同正文"
    )
    snapshot = build_run_snapshot(request)
    current = _task(
        job_id=uuid.UUID(request.job_id),
        node_id="node",
        status=TaskStatus.PENDING.value,
        input_json={
            **request.model_dump(mode="json"),
            "snapshot": snapshot,
            "input_fingerprint": snapshot["input_fingerprint"],
            "orchestration": {"run_fenced": True},
        },
    )
    source = _task(
        job_id=current.job_id,
        node_id="node",
        status=TaskStatus.SUCCESS.value,
        output_json={
            "cost_cny": 3.5,
            "node_patch": {
                "id": "node",
                "kind": "text",
                "status": "success",
                "content": "相同正文",
            },
        },
    )
    next_task = _task(
        job_id=current.job_id,
        batch_id=current.batch_id,
        batch_sequence=1,
        status=TaskStatus.PENDING.value,
    )
    session = _Session([next_task])
    applied = AsyncMock(
        return_value={
            "status": "applied",
            "patch": {"id": "node", "kind": "text", "status": "success"},
        }
    )
    dispatch = AsyncMock()
    monkeypatch.setattr(
        canvas_tasks,
        "CanvasService",
        lambda _session: SimpleNamespace(apply_task_result=applied),
    )
    monkeypatch.setattr(canvas_tasks, "record_canvas_dispatch", dispatch)

    await CanvasTaskService(session)._finish_from_cache(current, source, snapshot)

    assert current.status == TaskStatus.CACHED.value
    assert current.stage == "cached"
    assert current.output_json["cost_cny"] == 0.0
    assert current.output_json["cache_source_task_id"] == str(source.id)
    history = applied.await_args.kwargs["history"]
    assert history["status"] == TaskStatus.CACHED.value
    assert history["task_id"] == str(current.id)
    assert history["cost_cny"] == 0.0
    dispatch.assert_awaited_once_with(session, next_task.id, redelivery=True)


@pytest.mark.parametrize("predecessor_status", [None, TaskStatus.FAILED.value])
async def test_missing_or_failed_batch_predecessor_reaches_terminal(predecessor_status):
    task = _task(batch_sequence=1)
    predecessor = (
        _task(
            job_id=task.job_id,
            batch_id=task.batch_id,
            batch_sequence=0,
            status=predecessor_status,
        )
        if predecessor_status
        else None
    )
    downstream = _task(
        job_id=task.job_id,
        batch_id=task.batch_id,
        batch_sequence=2,
        status=TaskStatus.PENDING.value,
    )
    session = _Session([task, predecessor], downstream=[downstream])

    assert await CanvasTaskService(session).claim(task.id) is None

    assert task.status == TaskStatus.SKIPPED.value
    assert task.output_json["retryable"] is False
    assert downstream.status == TaskStatus.SKIPPED.value
    assert session.commits == 1


async def test_active_reuse_query_only_waits_for_a_strictly_older_task():
    captured = SimpleNamespace(statement=None)

    class Session:
        async def scalar(self, statement):
            captured.statement = statement
            return None

    task = _task(queued_at=datetime.now(UTC))
    await CanvasTaskService(Session())._reusable_task(
        task,
        "same-fingerprint",
        {TaskStatus.PENDING.value, TaskStatus.RUNNING.value},
    )

    sql = str(captured.statement)
    assert "job_tasks.queued_at <" in sql
    assert "job_tasks.queued_at =" in sql
    assert "job_tasks.id <" in sql


async def test_same_snapshot_creates_current_cache_placeholder_for_completed_task(monkeypatch):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    session = _Session()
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
    assert replay[0].id != first[0].id
    assert replay[0].batch_id != first[0].batch_id
    assert replay[0].client_request_id == "second"
    assert dispatch.await_count == 2


@pytest.mark.parametrize("active_status", [TaskStatus.PENDING.value, TaskStatus.RUNNING.value])
async def test_same_snapshot_creates_waiting_placeholder_for_active_task(
    monkeypatch, active_status
):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        current_version=1,
        meta={"work_mode": "agent"},
        product_brief={},
    )
    session = _Session()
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

    assert replay[0].id != first[0].id
    assert len([row for row in session.added if isinstance(row, JobTask)]) == 2
    assert dispatch.await_count == 2


def test_canvas_runtime_defaults():
    settings = Settings(_env_file=None)
    assert settings.canvas_project_concurrency == 2
    assert settings.canvas_task_max_attempts == 3
    assert settings.react_max_media_runs == 4
    assert settings.react_cost_confirmation_cny == 5.0
    assert settings.react_run_lease_sec == 3600
