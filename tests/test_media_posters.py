"""Server-side video poster extraction for asset-grid covers."""

from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_media
from boombuble.media import posters


@pytest.mark.asyncio
async def test_ensure_video_poster_extracts_and_caches(tmp_path, monkeypatch):
    sample = Path(
        "data/storage/jobs/8fc9306f-7493-4a62-a58f-b81997bff4b0/v1/free/"
        "fn_qwupbfz_43bf71195adc.mp4"
    )
    if not sample.is_file():
        pytest.skip("sample mp4 not present in workspace")

    monkeypatch.setattr(
        posters,
        "get_settings",
        lambda: Mock(storage_local_root=str(tmp_path)),
    )
    # Force local-file path (no CDN) so the test stays offline.
    monkeypatch.setattr(posters, "public_url", lambda _uri: None)
    storage = Mock()
    storage.resolve_local_path.return_value = sample
    storage.get_bytes = AsyncMock(side_effect=AssertionError("should not download"))
    monkeypatch.setattr(posters, "get_storage", lambda: storage)

    uri = "jobs/demo/sample.mp4"
    first = await posters.ensure_video_poster(uri)
    assert first.is_file()
    assert first.suffix == ".jpg"
    assert first.stat().st_size > 500

    # Second call hits cache — no second resolve needed beyond lock check.
    storage.resolve_local_path.reset_mock()
    second = await posters.ensure_video_poster(uri)
    assert second == first
    # Cache hit returns before materialize; resolve not required.
    storage.resolve_local_path.assert_not_called()


@pytest.mark.asyncio
async def test_get_media_poster_requires_authz_and_returns_jpeg(
    tmp_path, monkeypatch
):
    sample = Path(
        "data/storage/jobs/8fc9306f-7493-4a62-a58f-b81997bff4b0/v1/free/"
        "fn_qwupbfz_43bf71195adc.mp4"
    )
    if not sample.is_file():
        pytest.skip("sample mp4 not present in workspace")

    poster_path = tmp_path / "cover.jpg"
    poster_path.write_bytes(b"\xff\xd8\xff\xd9" + b"\x00" * 64)

    async def fake_access(_session, _uri, _user):
        return None

    async def fake_poster(uri: str, **_kwargs):
        assert uri == "s3://bucket/clip.mp4"
        return poster_path

    monkeypatch.setattr(routes_media, "ensure_uri_access", fake_access)
    monkeypatch.setattr(routes_media, "ensure_video_poster", fake_poster)

    response = await routes_media.get_media_poster(
        uri="s3://bucket/clip.mp4",
        session=Mock(),
        user=Mock(),
    )
    assert response.media_type == "image/jpeg"
    assert response.headers.get("content-disposition", "").startswith("inline")


@pytest.mark.asyncio
async def test_get_media_poster_404_when_extract_fails(monkeypatch):
    async def fake_access(_session, _uri, _user):
        return None

    async def boom(_uri: str, **_kwargs):
        raise RuntimeError("ffmpeg failed")

    monkeypatch.setattr(routes_media, "ensure_uri_access", fake_access)
    monkeypatch.setattr(routes_media, "ensure_video_poster", boom)

    with pytest.raises(HTTPException) as exc:
        await routes_media.get_media_poster(
            uri="s3://bucket/missing.mp4",
            session=Mock(),
            user=Mock(),
        )
    assert exc.value.status_code == 404
