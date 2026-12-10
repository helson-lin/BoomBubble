import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.responses import JSONResponse

from boombuble.agents import react_agent
from boombuble.agents.react_agent import ReactAgentRuntime
from boombuble.api import routes_jobs
from boombuble.db.models import Artifact
from boombuble.orchestrator import node_execution
from boombuble.orchestrator.canvas_runtime import sanitize_run_message
from boombuble.orchestrator.canvas_tasks import CanvasTaskService
from boombuble.orchestrator.node_execution import (
    NodeExecutionRequest,
    NodeExecutionResult,
    execute_node,
    normalize_node_output,
)


@pytest.mark.parametrize(
    ("kind", "runner_name", "expected"),
    [
        ("text", "run_text", {"prompt": "正文"}),
        (
            "gen_image",
            "run_gen_image",
            {
                "image_model": "image-model",
                "image_provider": "volcengine",
                "aspect_ratio": "9:16",
                "image_size": "1440x2560",
                "style_lock": "写实",
                "camera_control": {"shot": "close"},
                "variant_count": 2,
            },
        ),
        (
            "gen_video",
            "run_gen_video",
            {
                "video_model": "video-model",
                "video_provider": "minimax",
                "duration_sec": 8,
                "aspect_ratio": "16:9",
                "resolution": "1080p",
                "mode": "reference",
                "required_reference_count": 2,
                "camera_control": {"movement": "push"},
                "variant_count": 2,
            },
        ),
        (
            "tts",
            "run_gen_tts",
            {"provider": "tencent", "voice": "female-1", "prompt": "旁白"},
        ),
    ],
)
async def test_execute_node_dispatches_every_kind(monkeypatch, kind, runner_name, expected):
    output = {
        "ok": True,
        "kind": kind,
        "message": "ok",
        "text": "正文" if kind == "text" else None,
        "artifacts": [],
    }
    runners = {
        name: AsyncMock(return_value=output)
        for name in ("run_text", "run_gen_image", "run_gen_video", "run_gen_tts")
    }
    fake_module = SimpleNamespace(**runners)
    monkeypatch.setitem(sys.modules, "boombuble.agents.free_node", fake_module)
    import boombuble.agents as agents_package

    monkeypatch.setattr(agents_package, "free_node", fake_module, raising=False)
    runner = runners[runner_name]
    request = NodeExecutionRequest(
        job_id="job",
        version=3,
        node_id="node",
        kind=kind,
        prompt="旁白" if kind == "tts" else "提示词",
        content="正文",
        parent_uris=["file:///parent.png"],
        product_brief={"name": "商品"},
        model="image-model" if kind == "gen_image" else "video-model",
        provider="tencent" if kind == "tts" else "minimax" if kind == "gen_video" else "volcengine",
        voice="female-1",
        duration_sec=8,
        aspect_ratio="16:9" if kind == "gen_video" else "9:16",
        image_size="1440x2560",
        video_resolution="1080p",
        video_mode="reference",
        style_lock="写实",
        required_reference_count=2,
        camera_control={"movement": "push"} if kind == "gen_video" else {"shot": "close"},
        variant_count=2,
        provider_config_snapshot={"config_version": 7, "base_url": "https://queued.example"},
    )

    result = await execute_node(request)

    runner.assert_awaited_once()
    kwargs = runner.await_args.kwargs
    assert kwargs["job_id"] == "job"
    assert kwargs["version"] == 3
    assert kwargs["node_id"] == "node"
    for key, value in expected.items():
        assert kwargs[key] == value
    if kind != "text":
        assert kwargs["provider_config_snapshot"] == request.provider_config_snapshot
    assert result.kind == kind
    assert "artifacts" not in result.output


async def test_real_text_runner_reports_no_provider_and_zero_cost():
    result = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="text",
            kind="text",
            content="确定性正文",
        )
    )

    assert result.output["provider_invoked"] is False
    assert result.output["cost_cny"] == 0.0
    assert result.artifacts == []


def test_normalize_image_uses_selected_variant_and_maps_artifacts():
    request = NodeExecutionRequest(job_id="job", node_id="image", kind="gen_image", variant_count=2)
    result = normalize_node_output(
        request,
        {
            "message": "done",
            "variants": [
                {"id": "one", "local_uri": "file:///one.jpg", "remote_url": "https://one"},
                {"id": "two", "local_uri": "file:///two.jpg", "remote_url": "https://two"},
            ],
            "selected_variant_id": "two",
            "artifacts": [{"uri": "file:///one.jpg"}, {"uri": "file:///two.jpg"}],
        },
    )

    patch = result.patch_with_artifacts(["artifact-one", "artifact-two"])
    assert patch["selectedVariantId"] == "two"
    assert patch["outputUri"] == "file:///two.jpg"
    assert patch["remoteUrl"] == "https://two"
    assert patch["previewUrl"] == "/api/v1/media?uri=file%3A%2F%2F%2Ftwo.jpg"
    assert patch["previewKind"] == "image"
    assert patch["artifactIds"] == ["artifact-one", "artifact-two"]
    assert patch["variants"][1]["artifactId"] == "artifact-two"
    assert patch["variants"][1]["previewUrl"] == "/api/v1/media?uri=file%3A%2F%2F%2Ftwo.jpg"


@pytest.mark.parametrize(
    ("kind", "output", "expected"),
    [
        ("text", {"text": "最终正文"}, {"content": "最终正文"}),
        (
            "tts",
            {"audio": {"local_uri": "file:///voice.mp3"}},
            {
                "outputUri": "file:///voice.mp3",
                "previewKind": "audio",
                "previewUrl": "/api/v1/media?uri=file%3A%2F%2F%2Fvoice.mp3",
            },
        ),
        (
            "gen_video",
            {"primary_video_uri": "file:///clip.mp4"},
            {
                "outputUri": "file:///clip.mp4",
                "previewKind": "video",
                "previewUrl": "/api/v1/media?uri=file%3A%2F%2F%2Fclip.mp4",
            },
        ),
    ],
)
def test_normalize_non_image_outputs(kind, output, expected):
    request = NodeExecutionRequest(job_id="job", node_id="node", kind=kind)
    patch = normalize_node_output(request, {**output, "message": "ok"}).node_patch
    for key, value in expected.items():
        assert patch[key] == value


def test_normalize_image_preview_never_exposes_s3_uri(monkeypatch):
    from boombuble.config import Settings

    monkeypatch.setattr(
        "boombuble.media.uri_resolver.get_settings",
        lambda: Settings(
            storage_backend="s3",
            s3_endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
            s3_bucket="boombubble",
            s3_region="cn-shanghai",
            s3_addressing_style="auto",
            storage_public_base_url="https://oss.helson-lin.cn",
        ),
    )
    request = NodeExecutionRequest(job_id="job", node_id="image", kind="gen_image")
    patch = normalize_node_output(
        request,
        {
            "message": "done",
            "variants": [
                {
                    "id": "one",
                    "local_uri": "s3://boombubble/jobs/d9/v1/free/fn.jpg",
                }
            ],
            "selected_variant_id": "one",
        },
    ).node_patch
    assert patch["outputUri"] == "s3://boombubble/jobs/d9/v1/free/fn.jpg"
    assert patch["previewUrl"] == "https://oss.helson-lin.cn/jobs/d9/v1/free/fn.jpg"
    assert patch["variants"][0]["previewUrl"] == (
        "https://oss.helson-lin.cn/jobs/d9/v1/free/fn.jpg"
    )


class _Canvas:
    def __init__(self):
        self.graph = {
            "nodes": [
                {
                    "id": "character",
                    "kind": "gen_image",
                    "title": "角色设定图",
                    "referenceRole": "character",
                    "outputUri": "file:///character.jpg",
                    "status": "success",
                },
                {
                    "id": "video",
                    "kind": "gen_video",
                    "prompt": "角色走入镜头",
                    "modelProvider": "minimax",
                    "model": "video-model",
                    "status": "idle",
                },
            ],
            "edges": [],
        }

    async def get_graph(self, _job_id):
        return self.graph

    async def add_edge(self, _job_id, source, target):
        self.graph["edges"].append({"from": source, "to": target})
        return self.graph

    async def upsert_node(self, _job_id, patch):
        node = next(item for item in self.graph["nodes"] if item["id"] == patch["id"])
        node.update(patch)
        return self.graph


async def test_react_agent_does_not_auto_wire_unrelated_characters(monkeypatch):
    seen: list[NodeExecutionRequest] = []

    class TaskService:
        def __init__(self, _session):
            pass

        async def enqueue_explicit(self, _job_id, request, **_kwargs):
            seen.append(request)
            return SimpleNamespace(id=uuid.uuid4(), status="pending")

    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace",
        product_brief={},
        conversation=[],
        job_meta={},
        session=None,
        # This test covers node wiring, not the paid-media approval gate,
        # which has dedicated coverage in tests/test_react_agent.py.
        media_auto_approve=True,
    )
    canvas = _Canvas()
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 0}
    )

    output, artifacts = await runtime._run_canvas_node(canvas, "video")

    assert canvas.graph["edges"] == []
    assert seen[0].parent_uris == []
    assert seen[0].required_reference_count == 0
    assert artifacts == []
    assert output["status"] == "pending"
    assert output["nodes"][1].get("outputUri") is None
    manual_snapshot = CanvasTaskService.request_from_node(
        job=SimpleNamespace(
            id=runtime.job_id,
            current_version=1,
            meta={},
            product_brief={},
        ),
        graph=canvas.graph,
        node=canvas.graph["nodes"][1],
    )
    assert seen[0].model_dump() == manual_snapshot.model_dump()


def test_adapters_do_not_call_provider_runners_directly():
    root = Path(__file__).resolve().parents[1]
    for relative in ("boombuble/api/routes_jobs.py", "boombuble/agents/react_agent.py"):
        source = (root / relative).read_text(encoding="utf-8")
        assert "run_gen_image" not in source
        assert "run_gen_video" not in source
        assert "run_gen_tts" not in source
        assert "run_text" not in source


@pytest.mark.parametrize("kind", ["gen_image", "gen_video", "text", "tts"])
async def test_manual_adapter_forwards_all_inputs_without_agent_state(monkeypatch, kind):
    captured: list[NodeExecutionRequest] = []
    expected = NodeExecutionResult(
        kind=kind,
        output={"ok": True, "kind": kind},
        artifacts=[],
        node_patch={"id": "node", "kind": kind, "status": "success"},
    )

    async def fake_execute(request):
        captured.append(request)
        return expected

    monkeypatch.setattr(node_execution, "execute_node", fake_execute)
    result = await node_execution.execute_manual_node(
        job_id="job",
        version=4,
        node_id="node",
        kind=kind,
        prompt="提示词",
        content="正文",
        parent_uris=["file:///parent.png"],
        product_brief={"product_name": "商品"},
        model="model-1",
        provider="provider-1",
        voice="voice-1",
        duration_sec=9,
        aspect_ratio="9:16",
        image_size="1440x2560",
        video_resolution="1080p",
        video_mode="reference",
        style_lock="写实",
        required_reference_count=2,
        camera_control={"movement": "push"},
        variant_count=3,
    )

    assert result is expected
    request = captured[0]
    assert request.model_dump() == {
        "job_id": "job",
        "version": 4,
        "node_id": "node",
        "kind": kind,
        "prompt": "提示词",
        "content": "正文",
        "parent_uris": ["file:///parent.png"],
        "parent_artifact_ids": [],
        "reference_uris": [],
        "input_media": [],
        "operation_config": {},
        "product_brief": {"product_name": "商品"},
        "model": "model-1",
        "provider": "provider-1",
        "duration_sec": 9,
        "aspect_ratio": "9:16",
        "image_size": "1440x2560",
        "video_resolution": "1080p",
        "video_mode": "reference",
        "style_lock": "写实",
        "required_reference_count": 2,
        "camera_control": {"movement": "push"},
        "variant_count": 3,
        "voice": "voice-1",
        "provider_config_version": 0,
        "provider_config_snapshot": {},
        "input_fingerprint": None,
    }
    assert "agent_message" not in type(request).model_fields


def test_manual_route_uses_durable_task_adapter():
    source = (Path(__file__).resolve().parents[1] / "boombuble/api/routes_jobs.py").read_text(
        encoding="utf-8"
    )
    assert "CanvasTaskService(session).enqueue_explicit(" in source
    assert "execute_manual_node(" not in source
    assert "execute_node(" not in source


def test_worker_sanitizes_provider_error_before_persisting_failure():
    source = (Path(__file__).resolve().parents[1] / "boombuble/worker.py").read_text(
        encoding="utf-8"
    )
    handler = source[source.index("except Exception as exc", source.index("run_canvas_task")) :]
    classify_index = handler.index("diagnostics = classify_canvas_error(exc)")
    safe_index = handler.index('safe_error = str(diagnostics["technical_message"])')
    persist_index = handler.index("CanvasTaskService(session).fail")
    assert classify_index < safe_index < persist_index
    assert "diagnostics=diagnostics" in handler[safe_index : persist_index + 200]


def test_agent_sse_outer_failure_sanitizes_all_persisted_and_streamed_errors():
    source = (Path(__file__).resolve().parents[1] / "boombuble/api/routes_jobs.py").read_text(
        encoding="utf-8"
    )
    start = source.index("except Exception as exc", source.index("runtime = ReactAgentRuntime"))
    end = source.index("return StreamingResponse", start)
    handler = source[start:end]
    assert "safe_error = sanitize_run_message(str(exc))" in handler
    assert "failed.error_message = safe_error" in handler
    assert "error_message=safe_error" in handler
    assert '"message": safe_error' in handler
    assert '"failure_stage": event_state.failure_stage or "runtime.error"' in handler
    assert handler.count("str(exc)") == 1


@pytest.mark.parametrize(
    ("message", "secrets"),
    [
        ('{"Authorization":"Bearer token-value"}', ["token-value"]),
        ("{'authorization': 'Bearer abc.def.ghi'}", ["abc.def.ghi"]),
        ('{"apiKey":"sk-live-json-secret"}', ["sk-live-json-secret"]),
        ('{"api_key": "snake-secret"}', ["snake-secret"]),
        ("api-key=hyphen-secret", ["hyphen-secret"]),
        ("api key: space-secret", ["space-secret"]),
        ("SecretId=AKID-example SecretKey: top-secret", ["AKID-example", "top-secret"]),
        ('{"secret_id":"sid-value", "secret-key":"skey-value"}', ["sid-value", "skey-value"]),
    ],
)
def test_sanitize_run_message_redacts_header_and_json_credentials(message, secrets):
    sanitized = sanitize_run_message(message)
    for secret in secrets:
        assert secret not in sanitized
    assert "[REDACTED]" in sanitized


class _RouteSession:
    def __init__(self):
        self.added: list[object] = []

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        for row in self.added:
            if isinstance(row, Artifact) and row.id is None:
                row.id = uuid.uuid4()

    async def get(self, *_args, **_kwargs):
        return None

    async def rollback(self):
        return None

    async def commit(self):
        return None

    def expire_all(self):
        return None


class _RouteCanvas:
    def __init__(self, node):
        self.graph = {"nodes": [node], "edges": [], "revision": 1}
        self.patches: list[dict] = []

    async def get_graph(self, _job_id):
        return self.graph

    async def upsert_node(self, _job_id, patch):
        self.patches.append(dict(patch))
        self.graph["nodes"][0].update(patch)
        return self.graph

    async def set_style_lock(self, _job_id, _style, *, graph):
        return graph

    async def record_run_summary(self, *_args, **_kwargs):
        return None


@pytest.mark.parametrize(
    ("kind", "artifact_count"),
    [("gen_image", 2), ("gen_video", 2), ("text", 0), ("tts", 1)],
)
async def test_run_free_node_route_executes_without_agent_and_persists_artifacts_once(
    monkeypatch, kind, artifact_count
):
    job_id = uuid.uuid4()
    node = {
        "id": "target",
        "kind": kind,
        "status": "idle",
        "variantCount": 2,
        "durationSec": 8,
    }
    canvas = _RouteCanvas(node)
    session = _RouteSession()
    job = SimpleNamespace(
        id=job_id,
        meta={"work_mode": "free"},
        duration_sec=8,
        current_version=2,
        product_brief={},
    )
    captured = []
    descriptors = [
        {
            "artifact_type": (
                "audio" if kind == "tts" else "video" if kind == "gen_video" else "cover"
            ),
            "uri": f"file:///{kind}-{index}",
            "variant_index": index,
            "metadata": {"kind": kind},
        }
        for index in range(artifact_count)
    ]
    patch = {
        "id": "target",
        "kind": kind,
        "status": "success",
        "message": "done",
        "variantCount": 2,
        "variants": [],
        "selectedVariantId": None,
    }
    if kind == "text":
        patch["content"] = "正文"
    else:
        patch.update({"outputUri": f"file:///{kind}", "previewKind": kind})

    task = SimpleNamespace(id=uuid.uuid4(), status="pending")

    class TaskService:
        def __init__(self, _session):
            pass

        async def enqueue_explicit(self, _job_id, request, **_kwargs):
            captured.append(request)
            return task

    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(routes_jobs, "ensure_uris_access", AsyncMock())
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "CanvasTaskService", TaskService)
    monkeypatch.setattr(routes_jobs, "_dispatch_canvas_outbox", AsyncMock())
    monkeypatch.setattr(routes_jobs, "LEGACY_RUN_WAIT_SECONDS", 0)
    monkeypatch.setattr(
        routes_jobs,
        "provider_runtime_snapshot",
        lambda: {
            "image": {"provider": "volcengine", "model": "image-model"},
            "video": {"provider": "minimax", "model": "video-model"},
            "tts": {"provider": "tencent", "model": "voice-model"},
            "llm": {"provider": "deepseek", "model": "text-model"},
        },
    )
    body = routes_jobs.FreeNodeRunRequest(
        node_id="target",
        kind=kind,
        prompt="提示词",
        content="正文" if kind == "text" else None,
        parent_uris=["file:///parent.png"],
        reference_uris=["file:///reference.png"],
        model_provider="minimax" if kind in ("gen_image", "gen_video") else None,
        provider="tencent" if kind == "tts" else None,
        voice="voice-1" if kind == "tts" else None,
        variant_count=2,
    )

    response = await routes_jobs.run_free_node(
        str(job_id), body, session, SimpleNamespace(id=str(uuid.uuid4()), role="user")
    )

    assert body.agent_message is None
    assert captured[0].kind == kind
    assert captured[0].content == ("正文" if kind == "text" else None)
    assert captured[0].parent_uris == [
        "file:///parent.png",
        "file:///reference.png",
    ]
    assert len(canvas.graph["nodes"]) == 1
    assert canvas.graph["nodes"][0]["id"] == "target"
    assert canvas.graph["nodes"][0]["status"] == "idle"
    assert canvas.patches == []
    persisted = [row for row in session.added if isinstance(row, Artifact)]
    assert persisted == []
    assert isinstance(response, JSONResponse)
    assert response.status_code == 202
    assert artifact_count == len(descriptors)


async def test_agent_enqueues_without_persisting_artifacts(monkeypatch):
    class NoPersistenceSession:
        def add(self, _row):
            raise AssertionError("Agent execution adapter must not persist artifacts")

        async def get(self, *_args, **_kwargs):
            return None

    canvas = _Canvas()
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="trace-artifact-ownership",
        product_brief={},
        conversation=[],
        job_meta={},
        session=NoPersistenceSession(),
        # This test covers artifact ownership, not the paid-media approval
        # gate, which has dedicated coverage in tests/test_react_agent.py.
        media_auto_approve=True,
    )
    captured = []

    class TaskService:
        def __init__(self, _session):
            pass

        async def enqueue_explicit(self, _job_id, request, **_kwargs):
            captured.append(request)
            return SimpleNamespace(id=uuid.uuid4(), status="pending")

    monkeypatch.setattr(react_agent, "CanvasTaskService", TaskService)
    runtime._estimate_media_node = AsyncMock(  # type: ignore[method-assign]
        return_value={"known_cost_cny": 0.0, "unknown_cost_nodes": 0}
    )
    _output, artifacts = await runtime._run_canvas_node(canvas, "video")
    assert artifacts == []
    assert captured[0].kind == "gen_video"
