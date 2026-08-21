from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
import pytest

from boombuble.media import download


async def test_download_rejects_literal_private_and_credentialed_urls():
    with pytest.raises(download.UnsafeRemoteURLError, match="not public"):
        await download.download_bytes("http://127.0.0.1/private")
    with pytest.raises(download.UnsafeRemoteURLError, match="credentials"):
        await download.download_bytes("https://user:secret@example.com/media.png")


async def test_download_rejects_hostname_resolving_to_private_address(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("169.254.169.254", 80)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    with pytest.raises(download.UnsafeRemoteURLError, match="not public"):
        await download.download_bytes("http://metadata.example/media.png")


async def test_download_revalidates_redirect_targets(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("93.184.216.34", 80)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})

    with pytest.raises(download.UnsafeRemoteURLError, match="not public"):
        await download.download_bytes(
            "http://cdn.example/media.png",
            transport=httpx.MockTransport(handler),
        )


async def test_download_rejects_private_connected_peer_after_public_dns(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("93.184.216.34", 443)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    class PrivatePeer:
        def get_extra_info(self, name):
            return ("10.0.0.9", 443) if name == "server_addr" else None

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "image/png"},
            content=b"png-data",
            extensions={"network_stream": PrivatePeer()},
        )

    with pytest.raises(download.UnsafeRemoteURLError, match="not public"):
        await download.download_bytes(
            "https://cdn.example/media.png",
            transport=httpx.MockTransport(handler),
        )


async def test_download_accepts_public_media_and_strips_sensitive_log_parts(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("93.184.216.34", 443)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "image/png"},
            content=b"png-data",
        )

    value = await download.download_bytes(
        "https://cdn.example/media.png?signature=secret#fragment",
        transport=httpx.MockTransport(handler),
    )

    assert value == b"png-data"
    assert download._safe_url_for_log(
        "https://user:secret@cdn.example/media.png?signature=secret#fragment"
    ) == "https://cdn.example/media.png"


async def test_download_rejects_oversized_or_non_media_response(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("93.184.216.34", 443)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    def oversized(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4", "content-length": "9"},
            content=b"123456789",
        )

    with pytest.raises(download.RemoteMediaTooLargeError):
        await download.download_bytes(
            "https://cdn.example/media.mp4",
            max_bytes=8,
            transport=httpx.MockTransport(oversized),
        )

    def html(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=b"<html>login</html>",
        )

    with pytest.raises(download.UnsupportedRemoteMediaTypeError):
        await download.download_bytes(
            "https://cdn.example/media.mp4",
            transport=httpx.MockTransport(html),
        )


async def test_shared_client_is_reused_across_downloads(monkeypatch):
    loop = AsyncMock()
    loop.getaddrinfo.return_value = [
        (0, 0, 0, "", ("93.184.216.34", 80)),
    ]
    monkeypatch.setattr(download.asyncio, "get_running_loop", lambda: loop)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"png")

    # Injected transport replaces the HTTP layer; the shared-client selection
    # is what this test exercises.
    first = await download._get_shared_client()
    second = await download._get_shared_client()
    assert first is second

    data = await download.download_bytes(
        "http://cdn.example/media.png",
        transport=httpx.MockTransport(handler),
    )
    assert data == b"png"
