import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from boombuble.agents import free_node
from boombuble.media.compose import _run, find_ffmpeg
from boombuble.media.probe import probe_media_info
from boombuble.orchestrator import professional_video
from boombuble.orchestrator.canvas_estimates import estimate_nodes
from boombuble.orchestrator.canvas_ports import validate_and_normalize_graph
from boombuble.orchestrator.canvas_tasks import validate_professional_input_provenance
from boombuble.orchestrator.node_execution import NodeExecutionRequest, execute_node
from boombuble.schemas.enums import ArtifactType, TaskStatus
from boombuble.schemas.professional_video import (
    MediaQAReportV1,
    ScriptBreakdownV1,
    VariantExperimentV1,
)
from boombuble.storage.base import LocalStorage


async def _video(path: Path, *, color: str, audio: bool = True) -> None:
    command = [
        find_ffmpeg(),
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=180x320:d=1.2",
    ]
    if audio:
        command.extend(
            [
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1.2",
                "-c:a",
                "aac",
                "-shortest",
            ]
        )
    command.extend(
        ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    )
    code, _, error = await _run(command, label="professional-node-fixture")
    assert code == 0, error[-400:]


@pytest.fixture
def professional_storage(tmp_path, monkeypatch):
    storage = LocalStorage(tmp_path / "storage")
    monkeypatch.setattr(professional_video, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    return storage


async def test_professional_nodes_execute_through_shared_worker_contract(
    tmp_path, professional_storage
):
    script = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            version=3,
            node_id="breakdown",
            kind="script_breakdown",
            content="前三秒展示痛点。随后演示商品核心卖点。最后给出行动引导。",
            operation_config={"target_duration_sec": 12, "max_scenes": 8},
        )
    )
    assert script.kind == "script_breakdown"
    assert script.output["provider_invoked"] is False
    assert script.output["cost_cny"] == 0.0
    assert script.node_patch["previewKind"] is None
    breakdown = json.loads(script.node_patch["content"])
    assert len(breakdown["scenes"]) == 3
    assert breakdown["scenes"][0]["start"] == 0
    assert breakdown["scenes"][-1]["end"] == 12
    breakdown_uri = script.artifacts[0]["uri"]

    storyboard = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            version=3,
            node_id="storyboard",
            kind="storyboard",
            input_media=[{"uri": breakdown_uri, "port": "breakdown"}],
            operation_config={
                "default_shot_size": "close_up",
                "default_camera_motion": "slow_push",
            },
        )
    )
    board = json.loads(storyboard.node_patch["content"])
    assert len(board["shots"]) == 3
    assert board["shots"][0]["source_scene_id"] == "scene_01"
    assert {item["artifact_type"] for item in storyboard.artifacts} == {
        "storyboard",
        "subtitle",
    }

    source_a = tmp_path / "a.mp4"
    source_b = tmp_path / "b.mp4"
    await _video(source_a, color="blue")
    await _video(source_b, color="red")
    uri_a = await professional_storage.put_file("inputs/a.mp4", source_a, "video/mp4")
    uri_b = await professional_storage.put_file("inputs/b.mp4", source_b, "video/mp4")

    qa = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            version=3,
            node_id="qa",
            kind="media_qa",
            input_media=[{"uri": uri_a, "port": "video", "node_id": "video-a"}],
            operation_config={
                "expected_aspect_ratio": "9:16",
                "require_audio": True,
                "min_duration_sec": 1,
                "max_duration_sec": 2,
            },
        )
    )
    qa_report = json.loads(qa.node_patch["content"])
    assert qa_report["passed"] is True
    assert qa_report["source"]["width"] == 180
    assert qa_report["source"]["height"] == 320
    assert qa_report["source"]["audio_stream_count"] == 1
    qa_uri = qa.artifacts[0]["uri"]

    experiment = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            version=3,
            node_id="experiment",
            kind="variant_experiment",
            input_media=[
                {"uri": uri_a, "port": "video", "node_id": "video-a"},
                {"uri": uri_b, "port": "video", "node_id": "video-b"},
            ],
            operation_config={
                "objective_metric": "conversion_rate",
                "direction": "maximize",
                "metrics": {
                    "video-a": {"conversion_rate": 0.18},
                    "video-b": {"conversion_rate": 0.12},
                },
            },
        )
    )
    experiment_document = json.loads(experiment.node_patch["content"])
    assert experiment_document["status"] == "completed"
    assert experiment_document["winner_candidate_id"] == "video-a"
    assert experiment_document["media_generated"] is False

    published = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            version=3,
            node_id="publish",
            kind="publish_video",
            input_media=[
                {"uri": uri_a, "port": "video", "node_id": "video-a"},
                {"uri": qa_uri, "port": "qa", "node_id": "qa"},
                {
                    "uri": experiment.artifacts[0]["uri"],
                    "port": "experiment",
                    "node_id": "experiment",
                },
            ],
            operation_config={"target": "project_download"},
        )
    )
    assert published.node_patch["previewKind"] == "video"
    assert published.node_patch["outputUri"].endswith(".mp4")
    assert {item["artifact_type"] for item in published.artifacts} == {
        "video",
        "publish_manifest",
    }
    manifest = published.output["publish_manifest"]
    assert manifest["status"] == "ready"
    assert manifest["external_delivery"] is False
    assert manifest["target"] == "project_download"


async def test_publish_rejects_failed_or_mismatched_qa(tmp_path, professional_storage):
    source = tmp_path / "silent.mp4"
    await _video(source, color="black", audio=False)
    uri = await professional_storage.put_file("inputs/silent.mp4", source, "video/mp4")
    qa = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="qa",
            kind="media_qa",
            input_media=[{"uri": uri, "port": "video"}],
            operation_config={
                "expected_aspect_ratio": "9:16",
                "require_audio": True,
                "min_duration_sec": 1,
                "max_duration_sec": 2,
            },
        )
    )
    assert json.loads(qa.node_patch["content"])["passed"] is False

    with pytest.raises(ValueError, match="QA 未通过"):
        await execute_node(
            NodeExecutionRequest(
                job_id="job",
                node_id="publish",
                kind="publish_video",
                input_media=[
                    {"uri": uri, "port": "video"},
                    {"uri": qa.artifacts[0]["uri"], "port": "qa"},
                ],
            )
        )


def test_professional_document_schemas_reject_gaps_and_duplicate_candidates():
    with pytest.raises(ValidationError, match="continuous timeline"):
        ScriptBreakdownV1.model_validate(
            {
                "job_id": "job",
                "source_sha256": "0" * 64,
                "target_duration_sec": 4,
                "scenes": [
                    {
                        "scene_id": "one",
                        "start": 1,
                        "end": 4,
                        "beat": "开场",
                        "narration": "正文",
                    }
                ],
            }
        )

    with pytest.raises(ValidationError, match="passed must match"):
        MediaQAReportV1.model_validate(
            {
                "passed": True,
                "score": 100,
                "source": {
                    "uri": "artifact:qa-source",
                    "sha256": "2" * 64,
                    "size_bytes": 10,
                    "decodable": False,
                    "audio_stream_count": 0,
                },
                "checks": [
                    {
                        "check_id": "decodable_video",
                        "status": "pass",
                        "evidence_source": "ffprobe/ffmpeg decoded media",
                    }
                ],
            }
        )

    duplicate_candidate = {
        "candidate_id": "a",
        "uri": "file:///a.mp4",
        "source_sha256": "1" * 64,
    }
    with pytest.raises(ValidationError, match="distinct media"):
        VariantExperimentV1.model_validate(
            {
                "objective_metric": "conversion_rate",
                "status": "awaiting_metrics",
                "candidates": [
                    duplicate_candidate,
                    {**duplicate_candidate, "candidate_id": "b", "uri": "file:///b.mp4"},
                ],
            }
        )


async def test_professional_config_is_strict_and_long_narration_has_safe_subtitle(
    professional_storage,
):
    with pytest.raises(ValidationError, match="require_audio"):
        await execute_node(
            NodeExecutionRequest(
                job_id="job",
                node_id="qa",
                kind="media_qa",
                operation_config={"require_audio": "false"},
            )
        )

    long_text = "长" * 600
    breakdown = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="breakdown",
            kind="script_breakdown",
            prompt=long_text,
            operation_config={"target_duration_sec": 8, "max_scenes": 1},
        )
    )
    storyboard = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="storyboard",
            kind="storyboard",
            input_media=[{"uri": breakdown.artifacts[0]["uri"], "port": "breakdown"}],
        )
    )
    assert len(json.loads(storyboard.node_patch["content"])["shots"][0]["subtitle"]) == 500


async def test_probe_decodes_frames_and_rejects_a_truncated_video(tmp_path):
    source = tmp_path / "complete.mp4"
    await _video(source, color="green")
    complete = await probe_media_info(source)
    assert complete["decodable"] is True

    damaged = tmp_path / "damaged.mp4"
    payload = source.read_bytes()
    damaged.write_bytes(payload[: max(1, len(payload) * 2 // 3)])
    result = await probe_media_info(damaged)
    assert result["decodable"] is False


def test_persisted_media_identity_strips_signed_url_secrets():
    identity = professional_video._persisted_media_identity(
        {
            "uri": "https://user:secret@example.com/video.mp4?X-Amz-Signature=token#frag",
        }
    )
    assert identity == "https://example.com/video.mp4"
    assert "secret" not in identity
    assert "token" not in identity


async def test_professional_media_read_enforces_a_size_cap(
    tmp_path,
    professional_storage,
    monkeypatch,
):
    source = tmp_path / "oversized.mp4"
    source.write_bytes(b"too large")
    uri = await professional_storage.put_file("inputs/oversized.mp4", source, "video/mp4")
    monkeypatch.setattr(professional_video, "PROFESSIONAL_MEDIA_MAX_BYTES", 4)

    with pytest.raises(ValueError, match="不能超过"):
        await professional_video._read_uri(uri)


async def test_publish_requires_real_qa_artifact_and_successful_producer():
    job_id = uuid.uuid4()
    artifact_id = uuid.uuid4()
    producer_id = uuid.uuid4()
    uri = "file:///qa.json"
    artifact = SimpleNamespace(
        id=artifact_id,
        job_id=job_id,
        artifact_type=ArtifactType.QA.value,
        task_id=producer_id,
        uri=uri,
    )
    producer = SimpleNamespace(
        id=producer_id,
        job_id=job_id,
        kind="media_qa",
        status=TaskStatus.SUCCESS.value,
    )

    class Session:
        async def get(self, _model, key):
            return {artifact_id: artifact, producer_id: producer}.get(key)

    valid = NodeExecutionRequest(
        job_id=str(job_id),
        node_id="publish",
        kind="publish_video",
        input_media=[
            {
                "uri": uri,
                "port": "qa",
                "artifact_id": str(artifact_id),
            }
        ],
    )
    await validate_professional_input_provenance(Session(), valid)

    forged = valid.model_copy(
        update={"input_media": [{"uri": uri, "port": "qa"}]}
    )
    with pytest.raises(ValueError, match="缺少可验证产物身份"):
        await validate_professional_input_provenance(Session(), forged)


def test_professional_ports_form_a_typed_publish_chain():
    nodes = [
        {"id": "copy", "kind": "text"},
        {"id": "breakdown", "kind": "script_breakdown"},
        {"id": "storyboard", "kind": "storyboard"},
        {"id": "video-a", "kind": "gen_video"},
        {"id": "video-b", "kind": "gen_video"},
        {"id": "qa", "kind": "media_qa"},
        {"id": "experiment", "kind": "variant_experiment"},
        {"id": "publish", "kind": "publish_video"},
    ]
    _, edges = validate_and_normalize_graph(
        nodes,
        [
            {"from": "copy", "to": "breakdown"},
            {"from": "breakdown", "to": "storyboard"},
            {"from": "video-a", "to": "qa"},
            {"from": "video-a", "to": "experiment"},
            {"from": "video-b", "to": "experiment"},
            {"from": "video-a", "to": "publish"},
            {"from": "qa", "to": "publish"},
            {"from": "experiment", "to": "publish"},
        ],
    )
    assert [edge["toPort"] for edge in edges] == [
        "text",
        "breakdown",
        "video",
        "video",
        "video",
        "video",
        "qa",
        "experiment",
    ]


def test_professional_local_nodes_have_zero_cost_and_truthful_time_estimates():
    result = estimate_nodes(
        [
            {"id": kind, "kind": kind}
            for kind in (
                "script_breakdown",
                "storyboard",
                "media_qa",
                "variant_experiment",
                "publish_video",
            )
        ],
        {},
    )
    assert result["cost_cny"] == 0.0
    assert result["seconds"] is None
    assert result["known_seconds"] == 0.0
    assert result["unknown_time_nodes"] == 3
    assert result["unknown_cost_nodes"] == 0
