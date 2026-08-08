from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.requests import Request

from boombuble.api import routes_uploads
from boombuble.api.routes_uploads import ExtractVideoKeyframesRequest
from boombuble.media.compose import _run, find_ffmpeg
from boombuble.media.keyframes import (
    ExtractedKeyframe,
    extract_representative_keyframes,
    representative_timestamps,
)


def test_representative_timestamps_are_bounded_and_distributed():
    assert representative_timestamps(1.0) == [0.5]
    assert representative_timestamps(10.0, max_frames=6) == [0.1, 2.55, 5.0, 7.45, 9.9]
    assert len(representative_timestamps(120.0, max_frames=50)) == 12
    assert representative_timestamps(float("inf")) == []


@pytest.mark.anyio
async def test_extract_representative_keyframes_decodes_jpegs(tmp_path: Path):
    ffmpeg = find_ffmpeg()
    source = tmp_path / "source.mp4"
    code, _out, _err = await _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x120:d=5",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        label="test-keyframe-source",
    )
    assert code == 0

    frames = await extract_representative_keyframes(
        source, tmp_path / "frames", max_frames=3
    )

    assert len(frames) == 3
    assert [frame.timestamp_sec for frame in frames] == [0.1, 2.5, 4.9]
    assert all(frame.path.read_bytes().startswith(b"\xff\xd8") for frame in frames)


@pytest.mark.anyio
async def test_keyframe_route_authorizes_registers_and_returns_frames(
    monkeypatch, tmp_path: Path
):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    frame_paths = []
    for index in range(1, 3):
        path = tmp_path / f"frame_{index:02d}.jpg"
        path.write_bytes(b"\xff\xd8frame")
        frame_paths.append(path)

    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: source,
        put_file=AsyncMock(
            side_effect=[
                "file:///storage/keyframes/frame_01.jpg",
                "file:///storage/keyframes/frame_02.jpg",
            ]
        ),
    )
    registered = []

    def register(_session, **kwargs):
        registered.append(kwargs)
        return SimpleNamespace(id=uuid.uuid4())

    project_id = uuid.uuid4()
    monkeypatch.setattr(routes_uploads, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_uploads, "register_asset", register)
    monkeypatch.setattr(routes_uploads, "ensure_uri_access", AsyncMock())
    monkeypatch.setattr(
        routes_uploads,
        "ensure_project_access",
        AsyncMock(return_value=SimpleNamespace(id=project_id)),
    )
    monkeypatch.setattr(routes_uploads, "audit", AsyncMock())
    monkeypatch.setattr(
        routes_uploads,
        "extract_representative_keyframes",
        AsyncMock(
            return_value=[
                ExtractedKeyframe(frame_paths[0], 1, 0.1),
                ExtractedKeyframe(frame_paths[1], 2, 4.9),
            ]
        ),
    )

    session = SimpleNamespace(
        scalar=AsyncMock(return_value=project_id),
        flush=AsyncMock(),
        commit=AsyncMock(),
    )
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "server": ("testserver", 80),
            "path": "/api/v1/uploads/video-keyframes",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "root_path": "",
        }
    )
    user = SimpleNamespace(id=str(uuid.uuid4()), role="admin")

    result = await routes_uploads.extract_video_keyframes(
        ExtractVideoKeyframesRequest(
            uri="file:///storage/uploads/source.mp4",
            project_id=None,
            max_frames=6,
        ),
        request,
        session,
        user,
    )

    assert result["count"] == 2
    assert [item["timestamp_sec"] for item in result["items"]] == [0.1, 4.9]
    assert [item["kind"] for item in result["items"]] == ["image", "image"]
    assert len(registered) == 2
    assert registered[0]["source"] == "keyframe"
    assert registered[0]["metadata"]["source_uri"].endswith("source.mp4")
    routes_uploads.ensure_uri_access.assert_awaited_once()
    routes_uploads.ensure_project_access.assert_awaited_once_with(
        session, project_id, user, write=True
    )
    session.commit.assert_awaited_once()
