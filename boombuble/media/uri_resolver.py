"""Storage URI → externally consumable URL resolution.

Uploaded references / attachments live in object storage (s3://… or file://…).
LLMs, Agents and third-party APIs need a real URL instead of a storage key, so
every consumer resolves URIs through this module:

- http(s)://          → as-is (already public)
- s3:// + custom CDN  → https://<STORAGE_PUBLIC_BASE_URL>/<key>  (e.g. R2 custom domain)
- otherwise           → same-origin API proxy (/api/v1/media?uri=…)
"""

from __future__ import annotations

from urllib.parse import quote, urlparse

from boombuble.config import get_settings


def public_url(uri: str | None) -> str | None:
    """CDN/public URL for a storage URI when a public base is configured."""
    if not uri:
        return None
    if uri.startswith("http://") or uri.startswith("https://"):
        return uri
    settings = get_settings()
    base = (settings.storage_public_base_url or "").strip().rstrip("/")
    if base and uri.startswith("s3://"):
        key = urlparse(uri).path.lstrip("/")
        if key:
            return f"{base}/{key}"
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
