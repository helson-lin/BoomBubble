"""Media routing helpers: browser and provider-safe object consumption."""

import base64
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_media
from boombuble.media import uri_resolver


def _settings_with(public_base: str, **overrides):
    from boombuble.config import Settings

    values = {
        "storage_backend": "local",
        "s3_endpoint_url": "http://localhost:9000",
        "s3_bucket": "boombuble",
        "storage_public_base_url": public_base,
        **overrides,
    }
    return Settings(**values)


def test_public_url_r2_custom_domain(monkeypatch):
    monkeypatch.setattr(
        uri_resolver, "get_settings", lambda: _settings_with("https://media.example.com")
    )
    url = uri_resolver.public_url("s3://boombuble/jobs/j1/x/1.jpg")
    assert url == "https://media.example.com/jobs/j1/x/1.jpg"


def test_public_url_http_uri_passthrough(monkeypatch):
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))
    assert (
        uri_resolver.public_url("https://cdn.other/j.jpg")
        == "https://cdn.other/j.jpg"
    )


@pytest.mark.parametrize(
    "uri",
    [
        "http://cdn.example/image.png",
        "https://localhost/image.png",
        "https://127.0.0.1/image.png",
        "https://169.254.169.254/latest/meta-data",
        "https://user:password@cdn.example/image.png",
    ],
)
def test_public_url_rejects_unsafe_provider_fetch_targets(uri):
    with pytest.raises(ValueError):
        uri_resolver.public_url(uri)


def test_public_url_unconfigured_returns_none(monkeypatch):
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))
    assert uri_resolver.public_url("s3://boombuble/jobs/j1/x/1.jpg") is None


def test_public_url_oss_custom_domain(monkeypatch):
    from boombuble.config import Settings

    monkeypatch.setattr(
        uri_resolver,
        "get_settings",
        lambda: Settings(
            storage_backend="s3",
            s3_endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
            s3_bucket="boombubble",
            s3_region="cn-shanghai",
            s3_addressing_style="auto",
            storage_public_base_url="https://oss.helson-lin.cn",
        ),
    )
    assert (
        uri_resolver.public_url(
            "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"
        )
        == "https://oss.helson-lin.cn/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"
    )
    assert uri_resolver.consume_url(
        "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"
    ) == "https://oss.helson-lin.cn/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn.jpg"


def test_public_url_oss_virtual_host(monkeypatch):
    from boombuble.config import Settings

    monkeypatch.setattr(
        uri_resolver,
        "get_settings",
        lambda: Settings(
            storage_backend="s3",
            s3_endpoint_url="https://oss-cn-shanghai.aliyuncs.com",
            s3_bucket="boombubble",
            s3_region="cn-shanghai",
            s3_addressing_style="auto",
            storage_public_base_url="",
        ),
    )
    assert (
        uri_resolver.public_url("s3://boombubble/jobs/j1/x/1.jpg")
        == "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/x/1.jpg"
    )
    assert (
        uri_resolver.public_url(
            "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/x/1.jpg"
        )
        == "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/j1/x/1.jpg"
    )


def test_consume_url_falls_back_to_api_proxy(monkeypatch):
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))
    assert uri_resolver.consume_url("file:///data/storage/a.jpg").startswith(
        "/api/v1/media?uri="
    )
    assert uri_resolver.consume_url(
        "s3://b/k.jpg", request_base="https://app.example.com"
    ) == "https://app.example.com/api/v1/media?uri=s3%3A%2F%2Fb%2Fk.jpg"


@pytest.mark.asyncio
async def test_serve_uri_degrades_to_not_found_for_legacy_storage_uri(monkeypatch):
    storage = Mock()
    storage.resolve_local_path.side_effect = ValueError(
        "storage URI is outside the configured local root"
    )
    storage.get_bytes = AsyncMock(side_effect=ValueError("unsupported storage URI"))
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    with pytest.raises(HTTPException) as exc_info:
        await routes_media._serve_uri("legacy://bucket/image.png")

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_serve_uri_preview_uses_inline_content_disposition(tmp_path, monkeypatch):
    """Asset grid <video>/<img> must receive inline, not attachment."""
    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)

    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)
    monkeypatch.setattr(
        routes_media,
        "_resolve_safe_path",
        lambda _uri: media_file,
    )

    response = await routes_media._serve_uri("jobs/demo/clip.mp4")

    disposition = response.headers.get("content-disposition", "")
    assert disposition.startswith("inline")
    assert "clip.mp4" in disposition
    assert response.media_type == "video/mp4"


@pytest.mark.asyncio
async def test_serve_uri_download_uses_attachment_content_disposition(
    tmp_path, monkeypatch
):
    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)

    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)
    monkeypatch.setattr(
        routes_media,
        "_resolve_safe_path",
        lambda _uri: media_file,
    )

    response = await routes_media._serve_uri(
        "jobs/demo/clip.mp4", as_download=True, download_name="成片.mp4"
    )

    disposition = response.headers.get("content-disposition", "")
    assert disposition.startswith("attachment")
    assert response.media_type == "video/mp4"


@pytest.mark.asyncio
async def test_serve_uri_streamed_preview_is_inline(monkeypatch):
    storage = Mock()
    storage.resolve_local_path.side_effect = ValueError("not local")
    storage.get_bytes = AsyncMock(return_value=b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 8)
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    response = await routes_media._serve_uri("s3://bucket/jobs/demo/clip.mp4")

    disposition = response.headers.get("content-disposition", "")
    assert disposition.startswith("inline")
    assert response.media_type == "video/mp4"


@pytest.mark.asyncio
async def test_serve_uri_private_object_ignores_configured_public_domain(monkeypatch):
    """A private R2 bucket must still preview through the authenticated API."""
    storage = Mock()
    storage.resolve_local_path.return_value = None
    storage.get_bytes = AsyncMock(return_value=b"image-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    public_url_mock = Mock(
        return_value="https://media.example.com/jobs/demo/image.png",
    )
    monkeypatch.setattr(routes_media, "public_url", public_url_mock)

    response = await routes_media._serve_uri("s3://bucket/jobs/demo/image.png")

    assert response.status_code == 200
    assert response.media_type == "image/png"
    assert response.body == b"image-bytes"
    storage.get_bytes.assert_awaited_once_with(
        "s3://bucket/jobs/demo/image.png",
    )
    public_url_mock.assert_not_called()


@pytest.mark.asyncio
async def test_serve_uri_configured_oss_domain_streams_private_object(monkeypatch):
    storage = Mock()
    storage.resolve_local_path.return_value = None
    storage.get_bytes = AsyncMock(return_value=b"image-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(
        routes_media,
        "get_settings",
        lambda: _settings_with("https://oss.helson-lin.cn"),
    )
    monkeypatch.setattr(
        routes_media,
        "public_url",
        lambda uri: uri,
    )

    response = await routes_media._serve_uri(
        "https://oss.helson-lin.cn/jobs/demo/image.png"
    )

    assert response.status_code == 200
    assert response.body == b"image-bytes"
    storage.get_bytes.assert_awaited_once_with(
        "https://oss.helson-lin.cn/jobs/demo/image.png",
    )


@pytest.mark.asyncio
async def test_serve_uri_redirects_already_public_remote_media(monkeypatch):
    monkeypatch.setattr(
        routes_media,
        "public_url",
        lambda uri: uri,
    )

    response = await routes_media._serve_uri("https://cdn.example/image.png")

    assert response.status_code == 302
    assert response.headers["location"] == "https://cdn.example/image.png"


@pytest.mark.asyncio
async def test_serve_uri_presign_redirects_object_storage(monkeypatch):
    """Private s3 objects must 302 to a presigned URL instead of proxying bytes."""
    storage = Mock()
    storage.resolve_local_path.return_value = None
    storage.presign_get_url = Mock(
        return_value="https://boombubble.oss.example/jobs/demo/image.png?Signature=sig"
    )
    storage.get_bytes = AsyncMock(return_value=b"image-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    response = await routes_media._serve_uri("s3://bucket/jobs/demo/image.png")

    assert response.status_code == 302
    assert (
        response.headers["location"]
        == "https://boombubble.oss.example/jobs/demo/image.png?Signature=sig"
    )
    assert "max-age" in response.headers["cache-control"]
    storage.presign_get_url.assert_called_once()
    # The whole point of the redirect: no bytes flow through the API process.
    storage.get_bytes.assert_not_awaited()


@pytest.mark.asyncio
async def test_serve_uri_download_skips_presign_redirect(monkeypatch):
    """Downloads must stream through the API to keep Content-Disposition."""
    storage = Mock()
    storage.resolve_local_path.return_value = None
    storage.presign_get_url = Mock(
        return_value="https://boombubble.oss.example/jobs/demo/image.png?Signature=sig"
    )
    storage.get_bytes = AsyncMock(return_value=b"image-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    response = await routes_media._serve_uri(
        "s3://bucket/jobs/demo/image.png",
        as_download=True,
        download_name="参考图.png",
    )

    assert response.status_code == 200
    assert response.body == b"image-bytes"
    disposition = response.headers.get("content-disposition", "")
    assert disposition.startswith("attachment")
    storage.presign_get_url.assert_not_called()


@pytest.mark.asyncio
async def test_serve_uri_presign_failure_falls_back_to_streaming(monkeypatch):
    storage = Mock()
    storage.resolve_local_path.return_value = None
    storage.presign_get_url = Mock(side_effect=RuntimeError("signing unavailable"))
    storage.get_bytes = AsyncMock(return_value=b"image-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    response = await routes_media._serve_uri("s3://bucket/jobs/demo/image.png")

    assert response.status_code == 200
    assert response.body == b"image-bytes"


def _request_with_headers(**headers: str):
    from starlette.requests import Request

    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": "GET", "headers": raw})


@pytest.mark.asyncio
async def test_serve_uri_local_file_sends_immutable_cache_and_etag(tmp_path, monkeypatch):
    media_file = tmp_path / "image.png"
    media_file.write_bytes(b"png-bytes")
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)
    monkeypatch.setattr(routes_media, "_resolve_safe_path", lambda _uri: media_file)

    response = await routes_media._serve_uri("jobs/demo/image.png")

    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]
    etag = response.headers.get("etag")
    assert etag

    not_modified = await routes_media._serve_uri(
        "jobs/demo/image.png",
        request=_request_with_headers(**{"if-none-match": etag}),
    )
    assert not_modified.status_code == 304
    assert not_modified.headers["etag"] == etag


@pytest.mark.asyncio
async def test_serve_uri_buffered_fallback_sends_long_cache(monkeypatch):
    storage = Mock()
    storage.resolve_local_path.side_effect = ValueError("not local")
    storage.presign_get_url = Mock(return_value=None)
    storage.get_bytes = AsyncMock(return_value=b"video-bytes")
    monkeypatch.setattr(routes_media, "get_storage", lambda: storage)
    monkeypatch.setattr(routes_media, "public_url", lambda _uri: None)

    response = await routes_media._serve_uri("s3://bucket/jobs/demo/clip.mp4")

    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]


@pytest.mark.asyncio
async def test_provider_image_input_reads_private_storage_as_data_url(monkeypatch):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    storage = Mock(get_bytes=AsyncMock(return_value=png))
    monkeypatch.setattr(uri_resolver, "get_storage", lambda: storage)
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))

    value = await uri_resolver.provider_image_input("file:///uploads/reference.png")

    assert value.startswith("data:image/png;base64,")
    storage.get_bytes.assert_awaited_once_with("file:///uploads/reference.png")


@pytest.mark.asyncio
async def test_provider_image_input_unwraps_own_http_media_proxy(monkeypatch):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    storage = Mock(get_bytes=AsyncMock(return_value=png))
    monkeypatch.setattr(uri_resolver, "get_storage", lambda: storage)
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))

    value = await uri_resolver.provider_image_input(
        "http://localhost/api/v1/media?uri=file%3A%2F%2F%2Fuploads%2Freference.png",
        request_base="http://localhost/",
    )

    assert value.startswith("data:image/png;base64,")
    storage.get_bytes.assert_awaited_once_with("file:///uploads/reference.png")


def test_private_object_url_matches_configured_oss_domain():
    from boombuble.media.uri_resolver import is_private_object_url

    assert is_private_object_url(
        "https://oss.helson-lin.cn/jobs/d9/v1/free/fn.jpg"
    )
    assert not is_private_object_url("https://cdn.example.com/jobs/fn.jpg")


def test_as_storage_uri_unwraps_dashboard_media_proxy():
    from boombuble.media.uri_resolver import as_storage_uri

    assert (
        as_storage_uri("/api/v1/media?uri=file%3A%2F%2F%2Fgenerated.png")
        == "file:///generated.png"
    )
    assert (
        as_storage_uri("http://127.0.0.1:8000/api/v1/media?uri=s3%3A%2F%2Fbucket%2Fimg.png")
        == "s3://bucket/img.png"
    )
    assert as_storage_uri("s3://bucket/img.png") == "s3://bucket/img.png"


@pytest.mark.asyncio
async def test_provider_image_input_rejects_invalid_private_bytes(monkeypatch):
    storage = Mock(get_bytes=AsyncMock(return_value=b"not-an-image"))
    monkeypatch.setattr(uri_resolver, "get_storage", lambda: storage)
    monkeypatch.setattr(uri_resolver, "get_settings", lambda: _settings_with(""))

    with pytest.raises(ValueError, match="supported image"):
        await uri_resolver.provider_image_input("file:///uploads/fake.png")
