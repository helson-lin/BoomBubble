"""P0 canvas safety primitives: revisions, lock, cache history, and estimates."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from boombuble.orchestrator.canvas import (
    CanvasRevisionConflict,
    CanvasService,
    node_configuration_binding,
)
from boombuble.orchestrator.canvas_estimates import estimate_nodes
from boombuble.orchestrator.canvas_runtime import (
    MAX_NODE_RUN_HISTORY,
    append_run_history,
    execution_payload,
    node_input_fingerprint,
    sanitize_run_message,
)
from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.orchestrator.run_snapshot import build_run_snapshot


class _Result:
    def __init__(self, row):
        self.row = row

    def scalar_one_or_none(self):
        return self.row


class _Session:
    def __init__(self, job):
        self.job = job

    async def execute(self, *_args, **_kwargs):
        return _Result(self.job)

    async def commit(self):
        return None


def _job():
    return SimpleNamespace(
        id=uuid.uuid4(),
        meta={"work_mode": "free", "free_graph_revision": 1},
    )


async def test_graph_revision_is_monotonic_deduplicated_and_rejects_stale_save():
    job = _job()
    canvas = CanvasService(_Session(job))
    first = await canvas.replace_graph(
        job.id,
        [{"id": "image", "kind": "gen_image", "prompt": "A"}],
        [],
        base_revision=1,
    )
    assert first["revision"] == 2

    duplicate = await canvas.replace_graph(
        job.id,
        first["nodes"],
        first["edges"],
        base_revision=2,
    )
    assert duplicate["revision"] == 2

    with pytest.raises(CanvasRevisionConflict) as exc:
        await canvas.replace_graph(job.id, first["nodes"], [], base_revision=1)
    assert exc.value.actual == 2


async def test_locked_node_allows_move_and_runtime_patch_but_rejects_edit_and_delete():
    job = _job()
    canvas = CanvasService(_Session(job))
    graph = await canvas.replace_graph(
        job.id,
        [{"id": "image", "kind": "gen_image", "prompt": "A", "locked": True}],
        [],
    )
    moved = await canvas.upsert_node(job.id, {"id": "image", "x": 120, "y": 80})
    assert moved["nodes"][0]["x"] == 120
    runtime = await canvas.upsert_node(job.id, {"id": "image", "status": "success"})
    assert runtime["nodes"][0]["status"] == "success"
    with pytest.raises(ValueError, match="锁定"):
        await canvas.upsert_node(job.id, {"id": "image", "prompt": "B"})
    with pytest.raises(ValueError, match="锁定"):
        await canvas.delete_node(job.id, "image")
    assert graph["nodes"][0]["locked"] is True


async def test_locked_node_rejects_incident_edges_and_keeps_its_style_config():
    job = _job()
    canvas = CanvasService(_Session(job))
    await canvas.replace_graph(
        job.id,
        [
            {
                "id": "image",
                "kind": "gen_image",
                "prompt": "A",
                "locked": True,
                "styleLock": "old style",
            },
            {"id": "video", "kind": "gen_video", "prompt": "B"},
        ],
        [],
    )
    with pytest.raises(ValueError, match="锁定"):
        await canvas.add_edge(job.id, "image", "video")
    styled = await canvas.set_style_lock(job.id, "new global style")
    locked = next(node for node in styled["nodes"] if node["id"] == "image")
    assert locked["styleLock"] == "old style"


async def test_task_fence_prevents_parallel_claim_without_creating_canvas_revision():
    job = _job()
    canvas = CanvasService(_Session(job))
    graph = await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "content": "正文"}],
        [],
    )
    revision = graph["revision"]
    first_task = uuid.uuid4()

    assert await canvas.mark_task_running(job.id, "copy", first_task) == "applied"
    assert await canvas.mark_task_running(job.id, "copy", uuid.uuid4()) == "busy"

    current = await canvas.get_graph(job.id)
    assert current["revision"] == revision
    assert "activeTaskId" not in current["nodes"][0]


async def test_deleted_node_is_not_revived_by_late_task_result():
    job = _job()
    canvas = CanvasService(_Session(job))
    await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "content": "旧正文"}],
        [],
    )
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"
    await canvas.replace_graph(job.id, [], [])

    writeback = await canvas.apply_task_result(
        job.id,
        "copy",
        task_id,
        {"id": "copy", "kind": "text", "status": "success", "content": "旧结果"},
    )

    assert writeback["status"] == "missing"
    assert (await canvas.get_graph(job.id))["nodes"] == []


async def test_same_id_configuration_replacement_invalidates_old_task_result():
    job = _job()
    canvas = CanvasService(_Session(job))
    await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "prompt": "旧指令", "content": "旧正文"}],
        [],
    )
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"
    await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "prompt": "新指令", "content": "新正文"}],
        [],
    )

    writeback = await canvas.apply_task_result(
        job.id,
        "copy",
        task_id,
        {"id": "copy", "kind": "text", "status": "success", "content": "旧结果"},
    )

    assert writeback["status"] == "stale"
    node = (await canvas.get_graph(job.id))["nodes"][0]
    assert node["prompt"] == "新指令"
    assert node["content"] == "新正文"


async def test_invalidated_task_cannot_reacquire_after_same_id_is_recreated():
    job = _job()
    canvas = CanvasService(_Session(job))
    node = {"id": "copy", "kind": "text", "content": "正文"}
    await canvas.replace_graph(job.id, [node], [])
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"

    await canvas.replace_graph(job.id, [], [])
    await canvas.replace_graph(job.id, [node], [])

    assert (
        await canvas.mark_task_running(
            job.id,
            "copy",
            task_id,
            require_existing=True,
        )
        == "stale"
    )


async def test_queued_binding_distinguishes_delete_and_exact_same_id_recreate():
    job = _job()
    canvas = CanvasService(_Session(job))
    node = {"id": "copy", "kind": "text", "content": "完全相同"}
    queued = await canvas.replace_graph(job.id, [node], [])
    expected = node_configuration_binding(queued["nodes"], queued["edges"], "copy")

    await canvas.replace_graph(job.id, [], [])
    recreated = await canvas.replace_graph(job.id, [node], [])

    assert expected is not None
    assert node_configuration_binding(recreated["nodes"], recreated["edges"], "copy") != expected


async def test_edge_or_upstream_output_change_invalidates_downstream_task():
    job = _job()
    canvas = CanvasService(_Session(job))
    nodes = [
        {
            "id": "image-a",
            "kind": "gen_image",
            "status": "success",
            "outputUri": "file:///a.png",
        },
        {
            "id": "image-b",
            "kind": "gen_image",
            "status": "success",
            "outputUri": "file:///b.png",
        },
        {"id": "video", "kind": "gen_video", "prompt": "运动"},
    ]
    edge_a = {"id": "a-video", "from": "image-a", "to": "video"}
    await canvas.replace_graph(job.id, nodes, [edge_a])
    first_task = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "video", first_task) == "applied"

    edge_b = {"id": "b-video", "from": "image-b", "to": "video"}
    await canvas.replace_graph(job.id, nodes, [edge_b])
    assert (
        await canvas.apply_task_result(
            job.id,
            "video",
            first_task,
            {"status": "success", "outputUri": "file:///old.mp4"},
        )
    )["status"] == "stale"

    second_task = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "video", second_task) == "applied"
    changed_nodes = [
        {**node, "outputUri": "file:///b-new.png"} if node["id"] == "image-b" else node
        for node in nodes
    ]
    await canvas.replace_graph(job.id, changed_nodes, [edge_b])
    assert (
        await canvas.apply_task_result(
            job.id,
            "video",
            second_task,
            {"status": "success", "outputUri": "file:///stale.mp4"},
        )
    )["status"] == "stale"


async def test_upstream_character_semantics_invalidate_downstream_task():
    job = _job()
    canvas = CanvasService(_Session(job))
    nodes = [
        {
            "id": "image",
            "kind": "gen_image",
            "title": "商品图",
            "prompt": "商品",
            "status": "success",
            "outputUri": "file:///same.png",
        },
        {"id": "video", "kind": "gen_video", "prompt": "运动"},
    ]
    edges = [{"id": "image-video", "from": "image", "to": "video"}]
    await canvas.replace_graph(job.id, nodes, edges)
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "video", task_id) == "applied"

    changed = [
        {
            **node,
            "title": "角色设定图",
            "prompt": "角色三视图",
            "referenceRole": "character",
        }
        if node["id"] == "image"
        else node
        for node in nodes
    ]
    await canvas.replace_graph(job.id, changed, edges)

    writeback = await canvas.apply_task_result(
        job.id,
        "video",
        task_id,
        {"status": "success", "outputUri": "file:///stale.mp4"},
    )
    assert writeback["status"] == "stale"


async def test_rejected_graph_edit_does_not_invalidate_task_fence():
    job = _job()
    canvas = CanvasService(_Session(job))
    graph = await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "content": "正文"}],
        [],
    )
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"

    with pytest.raises(CanvasRevisionConflict):
        await canvas.replace_graph(
            job.id,
            [{"id": "copy", "kind": "text", "content": "冲突编辑"}],
            [],
            base_revision=graph["revision"] - 1,
        )

    result = await canvas.apply_task_result(
        job.id,
        "copy",
        task_id,
        {"status": "success", "content": "任务结果"},
    )
    assert result["status"] == "applied"


async def test_history_restore_is_existing_only_and_supersedes_active_task():
    job = _job()
    canvas = CanvasService(_Session(job))
    await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "content": "当前"}],
        [],
    )
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"

    restored = await canvas.restore_task_result(
        job.id,
        "copy",
        {
            "content": "历史",
            "restoredFromTaskId": "history-task",
            "runHistory": [{"id": "history-run"}],
        },
    )
    assert restored["status"] == "applied"
    assert (await canvas.get_graph(job.id))["nodes"][0]["content"] == "历史"
    assert (
        await canvas.apply_task_result(
            job.id,
            "copy",
            task_id,
            {"status": "success", "content": "晚到结果"},
        )
    )["status"] == "stale"

    await canvas.delete_node(job.id, "copy")
    missing = await canvas.restore_task_result(job.id, "copy", {"content": "不得复活"})
    assert missing["status"] == "missing"
    assert (await canvas.get_graph(job.id))["nodes"] == []


async def test_layout_edit_keeps_task_fence_and_allows_conditional_result():
    job = _job()
    canvas = CanvasService(_Session(job))
    await canvas.replace_graph(
        job.id,
        [{"id": "copy", "kind": "text", "prompt": "指令", "content": "旧正文"}],
        [],
    )
    task_id = uuid.uuid4()
    assert await canvas.mark_task_running(job.id, "copy", task_id) == "applied"
    await canvas.replace_graph(
        job.id,
        [
            {
                "id": "copy",
                "kind": "text",
                "prompt": "指令",
                "content": "旧正文",
                "x": 320,
                "y": 180,
            }
        ],
        [],
    )

    writeback = await canvas.apply_task_result(
        job.id,
        "copy",
        task_id,
        {"id": "copy", "kind": "text", "status": "success", "content": "新结果"},
    )

    assert writeback["status"] == "applied"
    node = (await canvas.get_graph(job.id))["nodes"][0]
    assert (node["x"], node["y"]) == (320.0, 180.0)
    assert node["content"] == "新结果"
    assert await canvas.release_task_fence(job.id, "copy", task_id) is False


async def test_version_restore_invalidates_task_fences_even_for_identical_nodes():
    task_id = uuid.uuid4()
    job = _job()
    job.meta["canvas_task_fences"] = {"copy": {"task_id": str(task_id)}}
    node = {"id": "copy", "kind": "text", "content": "正文"}

    await CanvasService(_Session(job))._reconcile_task_fences(
        job,
        [node],
        [],
        [node],
        [],
        preserve=False,
    )

    assert "canvas_task_fences" not in job.meta


def test_fingerprint_is_key_order_independent_and_changes_with_upstream_output():
    first = {
        "kind": "gen_video",
        "prompt": "move",
        "model": "video-1",
        "parentArtifactIds": ["artifact-a"],
    }
    reordered = {
        "parentArtifactIds": ["artifact-a"],
        "model": "video-1",
        "prompt": "move",
        "kind": "gen_video",
    }
    changed = {**first, "parentArtifactIds": ["artifact-b"]}
    assert node_input_fingerprint(first) == node_input_fingerprint(reordered)
    assert node_input_fingerprint(first) != node_input_fingerprint(changed)


def test_fingerprint_ignores_rotating_signed_query_parameters():
    first = execution_payload(
        kind="gen_image",
        prompt="same",
        content=None,
        model_provider="volcengine",
        model="seedream-1",
        variant_count=1,
        parent_uris=["https://cdn.example/image.png?signature=one&expires=1"],
        parent_artifact_ids=[],
        reference_uris=[],
        style_lock=None,
        settings={},
    )
    second = execution_payload(
        kind=first["kind"],
        prompt=first["prompt"],
        content=first["content"],
        model_provider=first["modelProvider"],
        model=first["model"],
        variant_count=first["variantCount"],
        parent_uris=["https://cdn.example/image.png?signature=two&expires=2"],
        parent_artifact_ids=first["parentArtifactIds"],
        reference_uris=first["referenceUris"],
        style_lock=first["styleLock"],
        settings=first["settings"],
    )
    assert node_input_fingerprint(first) == node_input_fingerprint(second)


def test_run_history_is_sanitized_latest_first_and_bounded():
    history = []
    for index in range(MAX_NODE_RUN_HISTORY + 5):
        history = append_run_history(
            history,
            status="failed" if index == 0 else "success",
            input_fingerprint=f"fingerprint-{index}",
            provider="volcengine",
            model="m1",
            message=" secret\nheader " + "x" * 800,
        )
    assert len(history) == MAX_NODE_RUN_HISTORY
    assert history[0]["inputFingerprint"] == "fingerprint-24"
    assert "\n" not in history[0]["message"]
    assert len(history[0]["message"]) <= 500


def test_run_message_redacts_common_credentials():
    sanitized = sanitize_run_message(
        "Authorization: Bearer token-value api_key=sk-example123456 secret_key=topsecret"
    )
    assert "token-value" not in sanitized
    assert "sk-example123456" not in sanitized
    assert "topsecret" not in sanitized
    assert sanitized.count("[REDACTED]") >= 3


@pytest.mark.parametrize(
    "message,secrets",
    [
        (
            '{"api_key":"sk-secret123456","SecretId":"AKIDEXAMPLE123",'
            '"SecretKey":"topsecret","Authorization":"Bearer token-value"}',
            ("sk-secret123456", "AKIDEXAMPLE123", "topsecret", "token-value"),
        ),
        (
            "api-key=plain-key Secret ID: sid-value secret_key=skey-value",
            ("plain-key", "sid-value", "skey-value"),
        ),
    ],
)
def test_run_message_redacts_structured_credentials(message, secrets):
    sanitized = sanitize_run_message(message)
    for secret in secrets:
        assert secret not in sanitized


def test_run_snapshot_redacts_credentials_inside_prompt_and_content():
    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="node",
            kind="text",
            prompt="Authorization: Bearer token-value",
            content="api_key=sk-example123456",
        )
    )
    assert "token-value" not in str(snapshot)
    assert "sk-example123456" not in str(snapshot)


def test_run_snapshot_is_secret_free_and_keeps_provider_config_version():
    snapshot = build_run_snapshot(
        NodeExecutionRequest(
            job_id="job",
            node_id="node",
            kind="gen_image",
            prompt="角色设定图",
            provider="volcengine",
            model="seedream-1",
            variant_count=2,
            parent_uris=["https://cdn.example/image.png?signature=secret"],
            parent_artifact_ids=["artifact-1"],
            reference_uris=["s3://bucket/reference.png"],
            style_lock="写实",
            image_size="1024x1024",
        )
    )

    assert snapshot["upstream"]["uris"] == ["https://cdn.example/image.png"]
    assert "signature=secret" not in str(snapshot)

    history = append_run_history(
        [],
        status="success",
        input_fingerprint=snapshot["input_fingerprint"],
        provider="volcengine",
        model="seedream-1",
        snapshot=snapshot,
    )
    assert history[0]["snapshot"]["input_fingerprint"] == snapshot["input_fingerprint"]


def test_history_keeps_generic_tts_and_text_restore_fields():
    tts = append_run_history(
        [],
        status="success",
        input_fingerprint="tts-fingerprint",
        provider="tencent",
        model="voice-1",
        artifact_ids=["audio-artifact"],
        output_uri="jobs/audio.wav",
        preview_kind="audio",
    )[0]
    text = append_run_history(
        [],
        status="success",
        input_fingerprint="text-fingerprint",
        provider=None,
        model=None,
        content="可恢复的文本结果",
    )[0]
    assert tts["outputUri"] == "jobs/audio.wav"
    assert tts["previewKind"] == "audio"
    assert text["content"] == "可恢复的文本结果"


def test_estimates_use_configured_units_and_keep_unknowns_unknown():
    nodes = [
        {
            "id": "image",
            "kind": "gen_image",
            "modelProvider": "volcengine",
            "model": "image-1",
            "variantCount": 2,
        },
        {
            "id": "video",
            "kind": "gen_video",
            "modelProvider": "minimax",
            "model": "video-1",
            "durationSec": 5,
        },
    ]
    configs = {
        ("volcengine", "image"): {
            "pricing": {
                "image-1": {"per_output": 0.12, "p50_seconds": 8},
            }
        }
    }
    estimate = estimate_nodes(nodes, configs)
    assert estimate["known_cost_cny"] == 0.24
    assert estimate["known_seconds"] == 16
    assert estimate["cost_cny"] is None
    assert estimate["seconds"] is None
    assert estimate["unknown_cost_nodes"] == 1
    assert estimate["unknown_time_nodes"] == 1


def test_text_estimate_is_explicitly_local_and_zero_cost():
    estimate = estimate_nodes(
        [{"id": "copy", "kind": "text", "content": "本地确定性正文"}],
        {("deepseek", "llm"): {"pricing": {"per_1k_chars": 99}}},
    )

    assert estimate["cost_cny"] == 0.0
    assert estimate["seconds"] == 0.0
    assert estimate["unknown_cost_nodes"] == 0
    assert estimate["unknown_time_nodes"] == 0
