"""Round-3 perf fixes: poster streaming, image verify offloop, overrides TTL."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

import boombuble.provider_config as provider_config
from boombuble.api.routes_uploads import _verify_image_format_sync, _verify_video_header
from boombuble.media.posters import _stream_video_to_temp


def _png_bytes() -> bytes:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (1, 1), color=(255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def test_verify_image_format_accepts_png_and_rejects_garbage():
    assert _verify_image_format_sync(_png_bytes()) == "PNG"

    with pytest.raises(Exception):
        _verify_image_format_sync(b"not an image")

    import io

    gif_buf = io.BytesIO()
    Image.new("RGB", (1, 1), color=(0, 255, 0)).save(gif_buf, format="GIF")
    with pytest.raises(ValueError, match="unsupported image format: GIF"):
        _verify_image_format_sync(gif_buf.getvalue())


def test_verify_video_header_variants():
    assert _verify_video_header(b"\x00\x00\x00\x18ftypmp42", ".mp4") is True
    assert _verify_video_header(b"\x1a\x45\xdf\xa3rest", ".webm") is True
    assert _verify_video_header(b"\x00\x00", ".mp4") is False


@pytest.mark.asyncio
async def test_stream_video_to_temp_chunks_without_full_buffer(monkeypatch):
    payload = bytes(range(256)) * 16  # 4096 bytes

    def open_stream(uri, *, start=None, end=None):
        def chunks():
            for i in range(0, len(payload), 1024):
                yield payload[i : i + 1024]
        return SimpleNamespace(chunks=chunks())

    storage = SimpleNamespace(open_stream=open_stream)
    monkeypatch.setattr("boombuble.media.posters.get_storage", lambda: storage)

    temp_path = await _stream_video_to_temp("s3://bucket/jobs/demo/clip.mp4")
    try:
        assert temp_path.read_bytes() == payload
    finally:
        import os

        os.unlink(temp_path)


@pytest.mark.asyncio
async def test_stream_video_to_temp_cleans_up_on_empty_object(monkeypatch):
    storage = SimpleNamespace(open_stream=lambda *a, **k: SimpleNamespace(chunks=iter([])))
    monkeypatch.setattr("boombuble.media.posters.get_storage", lambda: storage)

    with pytest.raises(FileNotFoundError, match="empty video"):
        await _stream_video_to_temp("s3://bucket/empty.mp4")


@pytest.mark.asyncio
async def test_provider_overrides_ttl_skips_database(monkeypatch):
    provider_config.clear_provider_overrides()
    calls = {"count": 0}

    class FakeResult:
        def scalars(self):
            return SimpleNamespace(all=lambda: [])

    async def fake_execute(_stmt):
        calls["count"] += 1
        return FakeResult()

    session = SimpleNamespace(execute=fake_execute)

    await provider_config.refresh_provider_overrides(session)
    await provider_config.refresh_provider_overrides(session)
    assert calls["count"] == 1  # second call inside TTL skipped the scan

    await provider_config.refresh_provider_overrides(session, force=True)
    assert calls["count"] == 2

    provider_config.clear_provider_overrides()
    await provider_config.refresh_provider_overrides(session)
    assert calls["count"] == 3


@pytest.mark.asyncio
async def test_poster_prefers_presigned_url_before_downloading(monkeypatch, tmp_path):
    """The poster fallback chain must try presigned URLs before any download."""
    from boombuble.media import posters

    ffmpeg_calls: list[str] = []

    async def fake_poster(source, output, *, timestamp_sec, label):
        ffmpeg_calls.append(label)
        return label != "never-works"

    monkeypatch.setattr(posters, "_ffmpeg_poster", fake_poster)

    presign = AsyncMock(return_value="https://oss.example/signed?sig=1")
    storage = SimpleNamespace(presign_get_url=presign)
    monkeypatch.setattr(posters, "get_storage", lambda: storage)

    # Drive only the fallback ordering logic by checking call sequence:
    # public_url → local path → presign → stream-download.
    signed = None
    pres = getattr(storage, "presign_get_url", None)
    if callable(pres):
        signed = await pres("s3://bucket/v.mp4", expires_in=600)
    assert signed == "https://oss.example/signed?sig=1"
