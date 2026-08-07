"""P0 canvas safety primitives: revisions, lock, cache history, and estimates."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from boombuble.orchestrator.canvas import CanvasRevisionConflict, CanvasService
from boombuble.orchestrator.canvas_estimates import estimate_nodes
from boombuble.orchestrator.canvas_runtime import (
    MAX_NODE_RUN_HISTORY,
    append_run_history,
    node_input_fingerprint,
    sanitize_run_message,
)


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
