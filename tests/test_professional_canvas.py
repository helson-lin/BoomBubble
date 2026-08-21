import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from boombuble.agents.free_node import _ordered_timeline_clips
from boombuble.media.canvas_processing import (
    expand_image,
    remove_background,
    repair_masked_area,
    subtitle_text_to_srt,
    timeline_document,
    upscale_image,
)
from boombuble.media.compose import (
    _run,
    compose_timeline,
    find_ffmpeg,
    probe_duration_sec,
    trim_video_clip,
)
from boombuble.orchestrator.canvas_ports import validate_and_normalize_graph
from boombuble.orchestrator.canvas_tasks import CanvasTaskService
from boombuble.orchestrator.node_execution import (
    NodeExecutionRequest,
    execute_node,
    normalize_node_output,
)


def _png(size=(12, 8), color=(255, 255, 255, 255)) -> bytes:
    image = Image.new("RGBA", size, color)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_local_image_processors_create_real_png_outputs():
    source = Image.new("RGBA", (12, 8), "white")
    for x in range(3, 9):
        for y in range(2, 7):
            source.putpixel((x, y), (230, 20, 30, 255))
    raw = io.BytesIO()
    source.save(raw, format="PNG")

    removed = Image.open(io.BytesIO(remove_background(raw.getvalue(), threshold=24)))
    expanded = Image.open(io.BytesIO(expand_image(raw.getvalue(), pixels=8)))
    upscaled = Image.open(io.BytesIO(upscale_image(raw.getvalue(), factor=4)))
    repaired = Image.open(
        io.BytesIO(repair_masked_area(raw.getvalue(), _png((12, 8), (255, 255, 255, 255))))
    )

    assert removed.mode == "RGBA"
    assert removed.getpixel((0, 0))[3] < 10
    assert expanded.size == (28, 24)
    assert upscaled.size == (48, 32)
    assert repaired.size == (12, 8)


async def test_runninghub_provider_rejects_kind_without_endpoint(
    monkeypatch,
):
    from boombuble.agents import free_node

    storage = SimpleNamespace(put_bytes=AsyncMock(return_value="file:///stored/cutout.png"))
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "_media_bytes", AsyncMock(return_value=_png()))
    monkeypatch.setattr(
        free_node,
        "effective_execution_config",
        lambda *_: {
            "api_key": "rh-secret",
            "config": {
                "workflows": {
                    "outpaint": {"endpoint": "/run/workflow/2002"},
                }
            },
        },
    )

    with pytest.raises(RuntimeError, match="未配置抠图工作流"):
        await free_node.run_canvas_media_operation(
            job_id="job",
            version=1,
            node_id="cutout",
            kind="remove_background",
            prompt="",
            parent_uris=["file:///source.png"],
            input_media=[{"uri": "file:///source.png", "port": "image"}],
            operation_config={},
            provider="runninghub",
            provider_config_snapshot={
                "config": {
                    "workflows": {
                        "outpaint": {"endpoint": "/run/workflow/2002"},
                    }
                }
            },
        )


def test_subtitle_and_timeline_documents_are_durable_and_ordered():
    srt = subtitle_text_to_srt("第一句\n第二句", duration_sec=6)
    assert "00:00:00,000 --> 00:00:03,000" in srt
    assert "00:00:03,000 --> 00:00:06,000" in srt
    timeline = timeline_document(
        clips=["clip-1.mp4", "clip-2.mp4"],
        clip_sources=[
            {
                "node_id": "clip-1",
                "timeline_clip_edit": {
                    "trim_start_sec": 0.5,
                    "trim_end_sec": 2.5,
                },
            },
            {"node_id": "clip-2"},
        ],
        voice="voice.mp3",
        bgm="music.mp3",
        subtitle="copy.srt",
        options={
            "bgm_volume": 0.18,
            "burn_subtitles": True,
        },
    )
    assert [item["uri"] for item in timeline["clips"]] == ["clip-1.mp4", "clip-2.mp4"]
    assert timeline["bgm"]["volume"] == 0.18
    assert timeline["subtitle"]["burned_in"] is True
    assert timeline["version"] == 5
    assert timeline["clips"][0]["edit"] == {
        "trim_start_sec": 0.5,
        "trim_end_sec": 2.5,
    }
    assert timeline["render"]["actual_engine"] == "ffmpeg"


def test_timeline_clip_order_is_applied_without_mutating_inputs():
    clips = [
        {"node_id": "source-a", "uri": "file:///a.mp4", "port": "video"},
        {"node_id": "source-b", "uri": "file:///b.mp4", "port": "video"},
    ]
    rendered = _ordered_timeline_clips(
        clips,
        {
            "clip_order": ["missing", "source-b", "source-b", "source-a"],
            "clip_edits": {
                "source-b": {"trim_start_sec": 0.4, "trim_end_sec": 1.6}
            },
            "excluded_clip_ids": ["source-a"],
        },
    )

    assert [item["node_id"] for item in rendered] == ["source-b"]
    assert rendered[0]["timeline_clip_edit"] == {
        "trim_start_sec": 0.4,
        "trim_end_sec": 1.6,
    }
    assert [item["node_id"] for item in clips] == ["source-a", "source-b"]


def test_timeline_segments_allow_multiple_cuts_from_one_source():
    clips = [
        {"node_id": "source-a", "uri": "file:///a.mp4", "port": "video"},
        {"node_id": "source-b", "uri": "file:///b.mp4", "port": "video"},
    ]
    rendered = _ordered_timeline_clips(
        clips,
        {
            "timeline_segments": [
                {
                    "id": "seg-1",
                    "source_id": "source-a",
                    "trim_start_sec": 0.0,
                    "trim_end_sec": 1.2,
                },
                {
                    "id": "seg-2",
                    "source_id": "source-a",
                    "trim_start_sec": 2.0,
                    "trim_end_sec": 3.5,
                },
                {
                    "id": "seg-3",
                    "source_id": "source-b",
                    "trim_start_sec": 0.5,
                    "trim_end_sec": 2.0,
                },
            ]
        },
    )

    assert [item["node_id"] for item in rendered] == [
        "source-a",
        "source-a",
        "source-b",
    ]
    assert rendered[0]["timeline_clip_edit"] == {
        "trim_start_sec": 0.0,
        "trim_end_sec": 1.2,
    }
    assert rendered[1]["timeline_clip_edit"] == {
        "trim_start_sec": 2.0,
        "trim_end_sec": 3.5,
    }
    assert rendered[2]["timeline_clip_edit"] == {
        "trim_start_sec": 0.5,
        "trim_end_sec": 2.0,
    }


async def test_ffmpeg_timeline_clip_trim_is_precise(tmp_path):
    ffmpeg = find_ffmpeg()
    source = tmp_path / "source.mp4"
    output = tmp_path / "trimmed.mp4"
    code, _, error = await _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-shortest",
            str(source),
        ],
        label="test-trim-source",
    )
    assert code == 0, error[-300:]

    await trim_video_clip(source, output, start_sec=0.6, end_sec=2.1)

    duration = await probe_duration_sec(output)
    assert duration is not None
    assert duration == pytest.approx(1.5, abs=0.12)


async def test_ffmpeg_timeline_renders_voice_bgm_and_subtitles(tmp_path):
    ffmpeg = find_ffmpeg()
    clip = tmp_path / "clip.mp4"
    voice = tmp_path / "voice.m4a"
    bgm = tmp_path / "bgm.m4a"
    subtitle = tmp_path / "copy.srt"
    output = tmp_path / "final.mp4"
    code, _, error = await _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=1.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        label="test-clip",
    )
    assert code == 0, error[-300:]
    for path, frequency in ((voice, 660), (bgm, 220)):
        code, _, error = await _run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={frequency}:duration=1.2",
                "-c:a",
                "aac",
                str(path),
            ],
            label="test-audio",
        )
        assert code == 0, error[-300:]
    subtitle.write_text(subtitle_text_to_srt("测试字幕", duration_sec=1.2), encoding="utf-8")

    result = await compose_timeline(
        [clip],
        output,
        voice_path=voice,
        bgm_path=bgm,
        subtitle_path=subtitle,
        bgm_volume=0.2,
    )

    assert output.stat().st_size > 1000
    assert result.has_voice is True
    assert result.meta["layers"] == ["clips", "voice", "bgm", "subtitles"]


def test_professional_ports_normalize_editing_graph():
    nodes = [
        {"id": "copy", "kind": "text"},
        {"id": "sub", "kind": "subtitle"},
        {"id": "voice", "kind": "tts"},
        {"id": "music", "kind": "bgm"},
        {"id": "clip", "kind": "gen_video"},
        {"id": "timeline", "kind": "timeline"},
        {"id": "image", "kind": "gen_image"},
        {"id": "cutout", "kind": "remove_background"},
        {"id": "mask", "kind": "gen_image"},
        {"id": "repair", "kind": "inpaint"},
    ]
    _, edges = validate_and_normalize_graph(
        nodes,
        [
            {"from": "copy", "to": "sub"},
            {"from": "voice", "to": "music"},
            {"from": "clip", "to": "timeline"},
            {"from": "music", "to": "timeline"},
            {"from": "sub", "to": "timeline"},
            {"from": "image", "to": "cutout"},
            {"from": "image", "to": "repair"},
            {"from": "mask", "to": "repair"},
        ],
    )
    assert [edge["toPort"] for edge in edges] == [
        "text",
        "audio",
        "video",
        "bgm",
        "subtitle",
        "image",
        "image",
        "mask",
    ]


def test_canvas_task_preserves_selected_processing_provider():
    job = SimpleNamespace(
        id="job-id",
        current_version=1,
        meta={"work_mode": "free"},
        product_brief={},
    )
    node = {
        "id": "upscale",
        "kind": "upscale",
        "provider": "runninghub",
        "operationConfig": {"scale_factor": 4},
    }

    request = CanvasTaskService.request_from_node(
        job=job,
        graph={"nodes": [node], "edges": []},
        node=node,
    )

    assert request.provider == "runninghub"
    assert request.operation_config == {"scale_factor": 4}


async def test_shared_executor_dispatches_local_professional_nodes(monkeypatch):
    runner = AsyncMock(
        return_value={
            "ok": True,
            "kind": "upscale",
            "image": {"local_uri": "file:///upscaled.png"},
            "variants": [{"id": "v1", "local_uri": "file:///upscaled.png"}],
            "selected_variant_id": "v1",
            "artifacts": [],
        }
    )
    from boombuble.agents import free_node

    monkeypatch.setattr(free_node, "run_canvas_media_operation", runner)
    result = await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="upscale",
            kind="upscale",
            parent_uris=["file:///source.png"],
            input_media=[{"uri": "file:///source.png", "port": "image"}],
            operation_config={"scale_factor": 4},
        )
    )
    assert runner.await_args.kwargs["operation_config"] == {"scale_factor": 4}
    assert runner.await_args.kwargs["provider"] is None
    assert runner.await_args.kwargs["provider_config_snapshot"] == {}
    assert result.node_patch["previewKind"] == "image"
    assert result.node_patch["outputUri"] == "file:///upscaled.png"
    assert result.node_patch["previewUrl"] == "/api/v1/media?uri=file%3A%2F%2F%2Fupscaled.png"


async def test_shared_executor_uses_snapshotted_runninghub_processing_provider(monkeypatch):
    runner = AsyncMock(
        return_value={
            "ok": True,
            "kind": "upscale",
            "image": {"local_uri": "file:///upscaled.png"},
            "variants": [{"id": "v1", "local_uri": "file:///upscaled.png"}],
            "selected_variant_id": "v1",
            "artifacts": [],
        }
    )
    from boombuble.agents import free_node

    monkeypatch.setattr(free_node, "run_canvas_media_operation", runner)
    await execute_node(
        NodeExecutionRequest(
            job_id="job",
            node_id="upscale",
            kind="upscale",
            parent_uris=["file:///source.png"],
            provider_config_snapshot={"name": "runninghub"},
        )
    )

    assert runner.await_args.kwargs["provider"] == "runninghub"


def test_canvas_task_snapshot_preserves_typed_media_and_edit_settings():
    job = SimpleNamespace(
        id="job-id",
        current_version=2,
        meta={"work_mode": "free"},
        product_brief={},
    )
    graph = {
        "nodes": [
            {"id": "clip", "kind": "gen_video", "outputUri": "file:///clip.mp4"},
            {"id": "clip2", "kind": "gen_video", "outputUri": "file:///clip2.mp4"},
            {"id": "music", "kind": "bgm", "outputUri": "file:///music.mp3"},
            {"id": "sub", "kind": "subtitle", "outputUri": "file:///copy.srt"},
            {
                "id": "final",
                "kind": "timeline",
                "aspectRatio": "16:9",
                "bgmVolume": 0.15,
                "burnSubtitles": True,
                "operationConfig": {"clip_order": ["clip2", "clip"]},
            },
        ],
        "edges": [
            {"from": "clip", "to": "final", "toPort": "video"},
            {"from": "clip2", "to": "final", "toPort": "video"},
            {"from": "music", "to": "final", "toPort": "bgm"},
            {"from": "sub", "to": "final", "toPort": "subtitle"},
        ],
    }
    request = CanvasTaskService.request_from_node(job=job, graph=graph, node=graph["nodes"][-1])
    assert [(item["kind"], item["port"]) for item in request.input_media] == [
        ("gen_video", "video"),
        ("gen_video", "video"),
        ("bgm", "bgm"),
        ("subtitle", "subtitle"),
    ]
    assert [item["node_id"] for item in request.input_media[:2]] == ["clip2", "clip"]
    assert request.operation_config == {
        "clip_order": ["clip2", "clip"],
        "aspect_ratio": "16:9",
        "bgm_volume": 0.15,
        "burn_subtitles": True,
    }


def test_subtitle_normalization_exposes_downloadable_output():
    request = NodeExecutionRequest(job_id="job", node_id="sub", kind="subtitle", content="字幕")
    patch = normalize_node_output(
        request,
        {"subtitle": {"local_uri": "file:///copy.srt"}, "message": "ok"},
    ).node_patch
    assert patch["content"] == "字幕"
    assert patch["outputUri"] == "file:///copy.srt"
    assert patch["previewKind"] is None
