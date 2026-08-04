"""Download remote media to bytes with retries."""

from __future__ import annotations

import asyncio

import httpx

from boombuble.logging_setup import get_logger

log = get_logger(__name__)

_DEFAULT_HEADERS = {
    "User-Agent": "BoomBuble/0.1 (+https://localhost; media-fetcher)",
    "Accept": "*/*",
}


async def download_bytes(
    url: str,
    *,
    timeout: float = 180.0,
    retries: int = 3,
    headers: dict[str, str] | None = None,
) -> bytes:
    """GET url → bytes. Retries on transport / timeout / 5xx."""
    if not url:
        raise ValueError("empty download url")
    hdrs = {**_DEFAULT_HEADERS, **(headers or {})}
    timeout_cfg = httpx.Timeout(connect=20.0, read=timeout, write=30.0, pool=20.0)
    last_exc: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            async with httpx.AsyncClient(
                timeout=timeout_cfg,
                follow_redirects=True,
                headers=hdrs,
            ) as client:
                resp = await client.get(url)
                if resp.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"server error {resp.status_code}",
                        request=resp.request,
                        response=resp,
                    )
                resp.raise_for_status()
                data = resp.content
                if not data:
                    raise RuntimeError("empty download body")
                return data
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            log.warning(
                "download_retry",
                attempt=attempt,
                url=url[:120],
                error=f"{type(exc).__name__}: {exc!r}",
            )
            if attempt < retries:
                await asyncio.sleep(1.0 * attempt)

    assert last_exc is not None
    raise RuntimeError(
        f"download failed after {retries} tries: {type(last_exc).__name__}: {last_exc!r}"
    ) from last_exc
