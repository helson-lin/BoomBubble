"""Cached still posters for video assets (asset-grid covers).

Generated MP4s often start on a black frame and are served via cross-origin CDN
redirects (no CORS), so the dashboard cannot reliably sample a frame in-browser.
Extract one JPEG server-side with FFmpeg and reuse it from a local cache.
"""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from pathlib import Path

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.compose import _run, find_ffmpeg
from boombuble.storage import get_storage

log = get_logger(__name__)

# Slightly into the clip — avoids the pure-black lead-in common on gen MP4s.
_DEFAULT_POSTER_TS = 0.8
_locks: dict[str, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()


def _poster_cache_path(uri: str) -> Path:
    root = Path(get_settings().storage_local_root).resolve()
    digest = hashlib.sha256(uri.encode("utf-8")).hexdigest()
    return root / ".posters" / f"{digest}.jpg"


async def _lock_for(key: str) -> asyncio.Lock:
    async with _locks_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _locks[key] = lock
        return lock


async def _materialize_video(uri: str) -> tuple[Path, bool]:
    """Return (local_path, is_temp). Prefer existing local file; else download."""
    storage = get_storage()
    settings = get_settings()
    root = Path(settings.storage_local_root).resolve()

    try:
        local = storage.resolve_local_path(uri)
        if local is not None and local.is_file():
            return local, False
    except (OSError, ValueError):
        pass

    # Hybrid / offline: relative keys or file:// under the configured local root.
    candidates: list[Path] = []
    if uri.startswith("file://"):
        candidates.append(Path(uri[7:]))
    elif not uri.startswith(("s3://", "http://", "https://")):
        candidates.append(root / uri.lstrip("/"))
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
            if resolved.is_file() and (
                resolved == root or root in resolved.parents
            ):
                return resolved, False
        except OSError:
            continue

    data = await storage.get_bytes(uri)
    if not data:
        raise FileNotFoundError(f"empty video for poster: {uri}")
    tmp = tempfile.NamedTemporaryFile(prefix="poster-src-", suffix=".mp4", delete=False)
    try:
        tmp.write(data)
        tmp.flush()
    finally:
        tmp.close()
    return Path(tmp.name), True


async def ensure_video_poster(
    uri: str,
    *,
    timestamp_sec: float = _DEFAULT_POSTER_TS,
) -> Path:
    """Return a cached JPEG path covering ``uri``, generating it if needed."""
    raw = (uri or "").strip()
    if not raw:
        raise ValueError("uri required")

    cache_path = _poster_cache_path(raw)
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return cache_path

    lock = await _lock_for(str(cache_path))
    async with lock:
        if cache_path.is_file() and cache_path.stat().st_size > 0:
            return cache_path

        cache_path.parent.mkdir(parents=True, exist_ok=True)
        source, is_temp = await _materialize_video(raw)
        tmp_out = cache_path.with_name(cache_path.stem + ".partial.jpg")
        try:
            ffmpeg = find_ffmpeg()
            ts = max(0.05, float(timestamp_sec))
            code, _out, err = await _run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{ts:.3f}",
                    "-i",
                    str(source),
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "4",
                    "-vf",
                    "scale='min(720,iw)':-2",
                    str(tmp_out),
                ],
                label="video-poster",
                expect_ok=False,
            )
            if code != 0 or not tmp_out.is_file() or tmp_out.stat().st_size <= 0:
                # Retry without -ss in case the clip is shorter than ts.
                code, _out, err = await _run(
                    [
                        ffmpeg,
                        "-y",
                        "-loglevel",
                        "error",
                        "-i",
                        str(source),
                        "-map",
                        "0:v:0",
                        "-frames:v",
                        "1",
                        "-q:v",
                        "4",
                        "-vf",
                        "scale='min(720,iw)':-2",
                        str(tmp_out),
                    ],
                    label="video-poster-fallback",
                    expect_ok=False,
                )
            if code != 0 or not tmp_out.is_file() or tmp_out.stat().st_size <= 0:
                log.warning(
                    "video_poster_failed",
                    uri=raw[:160],
                    code=code,
                    stderr=(err or "")[-400:],
                )
                raise RuntimeError("failed to extract video poster")
            tmp_out.replace(cache_path)
        finally:
            if is_temp:
                try:
                    source.unlink(missing_ok=True)
                except OSError:
                    pass
            if tmp_out.exists() and tmp_out != cache_path:
                try:
                    tmp_out.unlink(missing_ok=True)
                except OSError:
                    pass

        return cache_path
