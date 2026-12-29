"""Download remote media to bytes with retries."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Iterable
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from boombuble.logging_setup import get_logger

log = get_logger(__name__)

_DEFAULT_HEADERS = {
    "User-Agent": "BoomBubble/0.1 (+https://localhost; media-fetcher)",
    "Accept": "*/*",
}
_ALLOWED_SCHEMES = {"http", "https"}
_SAFE_CONTENT_TYPES = {
    "application/octet-stream",
    "application/pdf",
    "binary/octet-stream",
    "text/plain",
}
_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
_MAX_REDIRECTS = 5


class UnsafeRemoteURLError(ValueError):
    """Raised when a remote media URL could reach a non-public network."""


class RemoteMediaTooLargeError(ValueError):
    """Raised before a remote response can exhaust worker memory."""


class UnsupportedRemoteMediaTypeError(ValueError):
    """Raised for an explicitly non-media response such as HTML or JSON."""


def _safe_url_for_log(url: str) -> str:
    """Remove credentials, query strings, and fragments from log output."""

    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        port = None
    netloc = f"{host}:{port}" if port else host
    return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))[:160]


def _reject_non_public_addresses(addresses: Iterable[str], *, hostname: str) -> None:
    resolved = []
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError as exc:
            raise UnsafeRemoteURLError("remote media host resolved to an invalid address") from exc
        resolved.append(ip)
    if not resolved:
        raise UnsafeRemoteURLError("remote media host did not resolve to an address")
    if any(not ip.is_global for ip in resolved):
        raise UnsafeRemoteURLError(f"remote media host is not public: {hostname}")


async def _validate_remote_url(url: str) -> None:
    """Resolve one URL and reject loopback, private, link-local, and reserved hosts."""

    try:
        parsed = urlsplit(url)
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except ValueError as exc:
        raise UnsafeRemoteURLError("remote media URL has an invalid port") from exc
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").rstrip(".").lower()
    if scheme not in _ALLOWED_SCHEMES or not hostname:
        raise UnsafeRemoteURLError("remote media URL must use http or https")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeRemoteURLError("remote media URL must not contain credentials")
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise UnsafeRemoteURLError("remote media host is not public: localhost")

    try:
        literal = ipaddress.ip_address(hostname.split("%", 1)[0])
    except ValueError:
        loop = asyncio.get_running_loop()
        try:
            records = await loop.getaddrinfo(
                hostname,
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise RuntimeError("remote media hostname could not be resolved") from exc
        _reject_non_public_addresses(
            {str(record[4][0]) for record in records},
            hostname=hostname,
        )
    else:
        _reject_non_public_addresses([str(literal)], hostname=hostname)


def _validate_content_type(response: httpx.Response) -> None:
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    # Some signed object-store URLs omit Content-Type. Keep those compatible,
    # but reject an explicit non-media response such as an HTML login/error page.
    if not content_type:
        return
    if content_type.startswith(("image/", "video/", "audio/")):
        return
    if content_type in _SAFE_CONTENT_TYPES:
        return
    raise UnsupportedRemoteMediaTypeError(
        f"remote response is not a supported media type: {content_type}"
    )


def _validate_connected_peer(response: httpx.Response) -> None:
    """Reject DNS rebinding when httpx exposes the connected socket address."""

    stream = response.extensions.get("network_stream")
    get_extra_info = getattr(stream, "get_extra_info", None)
    if not callable(get_extra_info):
        return
    server_addr = get_extra_info("server_addr")
    if not server_addr:
        return
    address = server_addr[0] if isinstance(server_addr, tuple) else server_addr
    hostname = urlsplit(str(response.url)).hostname or ""
    _reject_non_public_addresses([str(address)], hostname=hostname)


async def _read_limited(response: httpx.Response, *, max_bytes: int) -> bytes:
    content_length = response.headers.get("content-length")
    if content_length:
        try:
            declared_size = int(content_length)
        except ValueError:
            declared_size = 0
        if declared_size > max_bytes:
            raise RemoteMediaTooLargeError(
                f"remote media exceeds the {max_bytes}-byte limit"
            )

    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > max_bytes:
            raise RemoteMediaTooLargeError(
                f"remote media exceeds the {max_bytes}-byte limit"
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise RuntimeError("empty download body")
    return data


async def _download_once(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int,
    headers: dict[str, str],
    timeout: httpx.Timeout,
) -> bytes:
    current_url = url
    for redirect_count in range(_MAX_REDIRECTS + 1):
        await _validate_remote_url(current_url)
        async with client.stream(
            "GET", current_url, headers=headers, timeout=timeout
        ) as response:
            _validate_connected_peer(response)
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    response.raise_for_status()
                if redirect_count >= _MAX_REDIRECTS:
                    raise UnsafeRemoteURLError("remote media URL has too many redirects")
                next_url = urljoin(current_url, location)
                if urlsplit(current_url).scheme.lower() == "https" and urlsplit(
                    next_url
                ).scheme.lower() == "http":
                    raise UnsafeRemoteURLError("remote media redirect cannot downgrade https")
                current_url = next_url
                continue
            if response.status_code >= 500:
                raise httpx.HTTPStatusError(
                    f"server error {response.status_code}",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            _validate_content_type(response)
            return await _read_limited(response, max_bytes=max_bytes)
    raise UnsafeRemoteURLError("remote media URL has too many redirects")


_shared_client: httpx.AsyncClient | None = None
_shared_client_lock: asyncio.Lock | None = None


async def _get_shared_client() -> httpx.AsyncClient:
    """Process-wide client so downloads reuse pooled connections."""
    global _shared_client, _shared_client_lock
    if _shared_client is not None and not _shared_client.is_closed:
        return _shared_client
    if _shared_client_lock is None:
        _shared_client_lock = asyncio.Lock()
    async with _shared_client_lock:
        if _shared_client is None or _shared_client.is_closed:
            _shared_client = httpx.AsyncClient(
                follow_redirects=False,
                headers=_DEFAULT_HEADERS,
                trust_env=False,
            )
    return _shared_client


async def download_bytes(
    url: str,
    *,
    timeout: float = 180.0,
    retries: int = 3,
    headers: dict[str, str] | None = None,
    max_bytes: int = _MAX_DOWNLOAD_BYTES,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """Download public media with SSRF, redirect, type, and size protection."""
    if not url:
        raise ValueError("empty download url")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    hdrs = {**_DEFAULT_HEADERS, **(headers or {})}
    timeout_cfg = httpx.Timeout(connect=20.0, read=timeout, write=30.0, pool=20.0)
    last_exc: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            if transport is not None:
                # Test/injected transport: keep a dedicated short-lived client.
                async with httpx.AsyncClient(
                    timeout=timeout_cfg,
                    follow_redirects=False,
                    headers=hdrs,
                    transport=transport,
                    trust_env=False,
                ) as client:
                    return await _download_once(
                        client, url, max_bytes=max_bytes, headers=hdrs, timeout=timeout_cfg
                    )
            client = await _get_shared_client()
            return await _download_once(
                client, url, max_bytes=max_bytes, headers=hdrs, timeout=timeout_cfg
            )
        except (
            RemoteMediaTooLargeError,
            UnsafeRemoteURLError,
            UnsupportedRemoteMediaTypeError,
        ):
            raise
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            log.warning(
                "download_retry",
                attempt=attempt,
                url=_safe_url_for_log(url),
                error=f"{type(exc).__name__}: {exc!r}",
            )
            if attempt < retries:
                await asyncio.sleep(1.0 * attempt)

    assert last_exc is not None
    raise RuntimeError(
        f"download failed after {retries} tries: {type(last_exc).__name__}: {last_exc!r}"
    ) from last_exc
