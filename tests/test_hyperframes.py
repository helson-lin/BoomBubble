import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from boombuble.config import Settings
from boombuble.media.hyperframes import (
    HyperFramesRenderError,
    render_timeline_with_hyperframes,
)


def test_settings_load_hyperframes_overlay_after_base_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "HYPERFRAMES_ENABLED=false\nHYPERFRAMES_RENDER_TOKEN=\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.hyperframes").write_text(
        "HYPERFRAMES_ENABLED=true\n"
        "HYPERFRAMES_RENDER_TOKEN=local-render-token-at-least-24-chars\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.hyperframes_enabled is True
    assert settings.hyperframes_render_token == "local-render-token-at-least-24-chars"


class FakeRenderClient:
    def __init__(self, response: httpx.Response):
        self.response = response
        self.calls: list[dict] = []

    async def post(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        return self.response


def _settings(**overrides) -> Settings:
    values = {
        "hyperframes_enabled": True,
        "hyperframes_renderer_url": "http://renderer.internal:8788",
        "hyperframes_render_token": "render-token-at-least-24-characters",
        **overrides,
    }
    return Settings(_env_file=None, **values)


async def test_hyperframes_client_sends_authenticated_edit_manifest(tmp_path, monkeypatch):
    first = tmp_path / "first.mp4"
    second = tmp_path / "second.mp4"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    output = tmp_path / "final.mp4"
    durations = {first: 5.0, second: 7.0}

    async def fake_probe(path):
        return durations.get(Path(path), 11.5)

    monkeypatch.setattr("boombuble.media.hyperframes.probe_duration_sec", fake_probe)
    response = httpx.Response(
        200,
        content=b"video" * 200,
        headers={
            "content-type": "video/mp4",
            "x-hyperframes-request-id": "hf-test",
        },
    )
    client = FakeRenderClient(response)

    result = await render_timeline_with_hyperframes(
        [first, second],
        output,
        clip_sources=[
            {"node_id": "a", "title": "开场"},
            {"node_id": "b", "title": "主体"},
        ],
        options={
            "fps": 24,
            "quality": "high",
            "transition_seconds": 0.6,
            "clip_edits": {
                "a": {"trim_start_sec": 1, "trim_end_sec": 4, "volume": 0.7},
                "b": {"transition": "none"},
            },
        },
        settings=_settings(),
        client=client,
    )

    call = client.calls[0]
    manifest = json.loads(call["data"]["manifest"])
    assert call["url"] == "http://renderer.internal:8788/v1/render"
    assert call["headers"]["Authorization"] == "Bearer render-token-at-least-24-characters"
    assert manifest["fps"] == 24
    assert manifest["quality"] == "high"
    assert manifest["clips"][0] == {
        "field": "clip_0",
        "node_id": "a",
        "segment_id": "segment:a:0",
        "label": "开场",
        "duration_sec": 5.0,
        "trim_start_sec": 1.0,
        "trim_end_sec": 4.0,
        "volume": 0.7,
        "transition": "crossfade",
    }
    assert manifest["clips"][1]["transition"] == "none"
    assert output.read_bytes() == response.content
    assert result.method == "hyperframes"
    assert result.meta["request_id"] == "hf-test"


async def test_hyperframes_manifest_preserves_two_splits_of_one_source(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    monkeypatch.setattr("boombuble.media.hyperframes.probe_duration_sec", AsyncMock(return_value=8))
    response = httpx.Response(200, content=b"video" * 200, headers={"content-type": "video/mp4"})
    client = FakeRenderClient(response)

    await render_timeline_with_hyperframes(
        [source, source],
        tmp_path / "out.mp4",
        clip_sources=[
            {
                "node_id": "source",
                "segment_id": "left",
                "timeline_segment": {
                    "trim_start_sec": 0,
                    "trim_end_sec": 3.5,
                    "volume": 1,
                    "transition": "crossfade",
                },
            },
            {
                "node_id": "source",
                "segment_id": "right",
                "timeline_segment": {
                    "trim_start_sec": 3.5,
                    "trim_end_sec": 8,
                    "volume": 0.5,
                    "transition": "none",
                },
            },
        ],
        settings=_settings(),
        client=client,
    )

    manifest = json.loads(client.calls[0]["data"]["manifest"])
    assert [item["segment_id"] for item in manifest["clips"]] == ["left", "right"]
    assert [(item["trim_start_sec"], item["trim_end_sec"]) for item in manifest["clips"]] == [
        (0, 3.5),
        (3.5, 8),
    ]
    assert manifest["clips"][1]["volume"] == 0.5


async def test_hyperframes_client_requires_enabled_service_and_strong_token(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"clip")
    with pytest.raises(HyperFramesRenderError, match="尚未启用"):
        await render_timeline_with_hyperframes(
            [clip],
            tmp_path / "out.mp4",
            clip_sources=[{}],
            settings=_settings(hyperframes_enabled=False),
        )
    with pytest.raises(ValueError, match="at least 24 characters"):
        _settings(hyperframes_render_token="short")


async def test_hyperframes_client_surfaces_safe_remote_error(tmp_path, monkeypatch):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"clip")

    async def no_duration(_):
        return None

    monkeypatch.setattr("boombuble.media.hyperframes.probe_duration_sec", no_duration)
    client = FakeRenderClient(httpx.Response(500, json={"error": "Chrome 启动失败"}))
    with pytest.raises(HyperFramesRenderError, match="Chrome 启动失败"):
        await render_timeline_with_hyperframes(
            [clip],
            tmp_path / "out.mp4",
            clip_sources=[{}],
            settings=_settings(),
            client=client,
        )
