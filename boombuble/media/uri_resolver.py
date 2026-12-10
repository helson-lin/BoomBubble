"""Storage URI → externally consumable URL resolution.

Uploaded references / attachments live in object storage. New object-store
writes persist a public HTTPS URL when one is known; older rows may still use
s3:// or file://. LLMs, Agents and third-party APIs need a real URL instead of
a storage key, so every consumer resolves URIs through this module:

- http(s)://          → as-is (already public)
- s3:// + custom CDN  → https://<STORAGE_PUBLIC_BASE_URL>/<key>  (e.g. R2 custom domain)
- otherwise           → same-origin API proxy (/api/v1/media?uri=…)
"""

from __future__ import annotations

import base64
import binascii
import io
import ipaddress
from urllib.parse import parse_qs, quote, unquote, urlparse

from PIL import Image, UnidentifiedImageError

from boombuble.config import get_settings
from boombuble.storage import get_storage
from boombuble.storage.base import persist_object_uri

MAX_PROVIDER_IMAGE_BYTES = 8 * 1024 * 1024
_PROVIDER_IMAGE_MIME = {
    "GIF": "image/gif",
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def validate_public_https_url(uri: str) -> str:
    """Reject remote URLs that are unsafe to hand to providers for fetching."""

    parsed = urlparse(str(uri).strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("remote media URL must use public HTTPS")
    if parsed.username or parsed.password:
        raise ValueError("remote media URL must not contain credentials")
    host = parsed.hostname.strip().lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("remote media URL host is not public")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return uri
    if not address.is_global:
        raise ValueError("remote media URL address is not public")
    return uri


def public_url(uri: str | None) -> str | None:
    """CDN/public URL for a storage URI when a public object URL is known."""
    if not uri:
        return None
    if uri.startswith(("http://", "https://")):
        return validate_public_https_url(uri)
    settings = get_settings()
    if not uri.startswith("s3://"):
        return None
    if settings.storage_backend not in {"s3", "r2"}:
        base = (settings.storage_public_base_url or "").strip().rstrip("/")
        if not base:
            return None
        key = urlparse(uri).path.lstrip("/")
        return validate_public_https_url(f"{base}/{key}") if key else None
    key = urlparse(uri).path.lstrip("/")
    if not key:
        return None
    derived = persist_object_uri(
        key,
        bucket=settings.s3_bucket if settings.storage_backend == "s3" else settings.r2_bucket,
        endpoint_url=(
            settings.s3_endpoint_url
            if settings.storage_backend == "s3"
            else settings.r2_endpoint
        ),
        public_base_url=settings.storage_public_base_url,
        addressing_style=settings.s3_addressing_style,
    )
    if derived.startswith(("http://", "https://")):
        try:
            return validate_public_https_url(derived)
        except ValueError:
            return None
    return None


def api_proxy_url(uri: str, *, request_base: str | None = None) -> str:
    """Same-origin proxy URL for a storage URI (optionally absolute)."""
    path = f"/api/v1/media?uri={quote(uri, safe='')}"
    if request_base:
        return f"{request_base.rstrip('/')}{path}"
    return path


def consume_url(uri: str, *, request_base: str | None = None) -> str:
    """Best URL to hand to an LLM / Agent / external API for this URI."""
    return public_url(uri) or api_proxy_url(uri, request_base=request_base)


# Custom domains that look public but are served from a private bucket.
# The dashboard already proxies these; workers must use storage credentials.
_PRIVATE_OBJECT_HOSTS = {
    "oss.helson-lin.cn",
    "boombubble.oss-cn-shanghai.aliyuncs.com",
}


def is_private_object_url(uri: str | None) -> bool:
    """Whether an HTTPS URL is our object domain and must not be fetched anonymously."""

    value = str(uri or "").strip()
    if not value.startswith(("http://", "https://")):
        return False
    configured = (get_settings().storage_public_base_url or "").strip().rstrip("/")
    if configured and value.split("?", 1)[0].startswith(f"{configured}/"):
        return True
    host = (urlparse(value).hostname or "").strip(".").lower()
    return host in _PRIVATE_OBJECT_HOSTS


def as_storage_uri(uri: str | None, *, request_base: str | None = None) -> str:
    """Recover a durable storage URI from a graph field or media proxy URL."""

    value = str(uri or "").strip()
    if not value:
        return ""
    proxied = _proxied_storage_uri(value, request_base=request_base)
    return proxied or value


def _proxied_storage_uri(uri: str, *, request_base: str | None = None) -> str | None:
    """Recover the authorized storage URI from our own dashboard media proxy."""

    parsed = urlparse(str(uri).strip())
    if parsed.path != "/api/v1/media":
        return None
    if parsed.scheme or parsed.netloc:
        host = (parsed.hostname or "").strip(".").lower()
        if request_base:
            expected = urlparse(request_base)
            if (parsed.scheme.lower(), parsed.netloc.lower()) != (
                expected.scheme.lower(),
                expected.netloc.lower(),
            ):
                return None
        elif host not in {"localhost", "127.0.0.1", "::1"}:
            return None
    values = parse_qs(parsed.query).get("uri") or []
    recovered = unquote(values[0]).strip() if values else ""
    return recovered or None


def _validate_image_bytes(data: bytes) -> str:
    if not data:
        raise ValueError("visual input is empty")
    if len(data) > MAX_PROVIDER_IMAGE_BYTES:
        raise ValueError("visual input exceeds the 8 MiB provider limit")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            image_format = str(image.format or "").upper()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("visual input is not a supported image") from exc
    mime_type = _PROVIDER_IMAGE_MIME.get(image_format)
    if mime_type is None:
        raise ValueError("visual input must be PNG, JPEG, WEBP or GIF")
    return mime_type


async def provider_image_input(uri: str, *, request_base: str | None = None) -> str:
    """Return a provider-readable visual input without exposing auth-only URLs.

    Public HTTPS inputs remain URLs. Authorized private storage is read by the
    server and converted to a bounded image data URL. The API route is
    responsible for authorizing the original URI before calling this helper.
    """

    value = str(uri or "").strip()
    if not value:
        raise ValueError("visual input URI is empty")
    if value.startswith("data:"):
        header, separator, encoded = value.partition(",")
        if not separator or ";base64" not in header.lower():
            raise ValueError("visual data URL must use base64 encoding")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("visual data URL is invalid") from exc
        mime_type = _validate_image_bytes(data)
        return f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"

    proxied = _proxied_storage_uri(value, request_base=request_base)
    if proxied:
        value = proxied

    if value.startswith(("http://", "https://")) and not is_private_object_url(value):
        return validate_public_https_url(value)

    public = public_url(value)
    if public and is_private_object_url(public):
        public = None
    if public:
        return public
    try:
        data = await get_storage().get_bytes(value)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("visual input could not be read from authorized storage") from exc
    mime_type = _validate_image_bytes(data)
    return f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"
