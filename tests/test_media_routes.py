"""Media routing helpers: public CDN URL mapping for object storage."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_media
from boombuble.media import uri_resolver


def _settings_with(public_base: str):
    from boombuble.config import Settings

    return Settings(storage_public_base_url=public_base)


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
