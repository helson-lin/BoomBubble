"""Cached still posters for video assets (asset-grid covers).

Generated MP4s often start on a black frame and are served via cross-origin CDN
redirects (no CORS), so the dashboard cannot reliably sample a frame in-browser.
Extract one JPEG server-side with FFmpeg and reuse it from a local cache.

Important: poster extraction must NOT stampede the API process. Asset list open
fires one request per video card; downloading full objects + ffmpeg on every
request will block the single uvicorn worker so images and videos all hang.
"""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from pathlib import Path

from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.compose import _run, find_ffmpeg
from boombuble.media.uri_resolver import public_url
from boombuble.storage import get_storage

log = get_logger(__name__)

# Slightly into the clip — avoids the pure-black lead-in common on gen MP4s.
_DEFAULT_POSTER_TS = 0.8
# Cap concurrent extractions so listing assets cannot starve media redirects.
_EXTRACT_SLOTS = asyncio.Semaphore(2)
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


async def _stream_video_to_temp(raw: str) -> Path:
    """Stream an object to a temp file chunk-by-chunk (memory-bounded)."""

    storage = get_storage()
    tmp = tempfile.NamedTemporaryFile(prefix="poster-src-", suffix=".mp4", delete=False)
    tmp.close()
    temp_path = Path(tmp.name)
    try:
        open_stream = getattr(storage, "open_stream", None)
        if callable(open_stream):
            stream = await asyncio.to_thread(open_stream, raw)
            loop = asyncio.get_running_loop()

            def _drain() -> int:
                total = 0
                with temp_path.open("wb") as sink:
                    for chunk in stream.chunks:
                        sink.write(chunk)
                        total += len(chunk)
                return total

            written = await loop.run_in_executor(None, _drain)
            if written <= 0:
                raise FileNotFoundError(f"empty video for poster: {raw}")
            return temp_path
        data = await storage.get_bytes(raw)
        if not data:
            raise FileNotFoundError(f"empty video for poster: {raw}")
        await asyncio.to_thread(temp_path.write_bytes, data)
        return temp_path
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def _local_video_path(uri: str) -> Path | None:
    """Return an on-disk path when the object is already local (no network)."""
    storage = get_storage()
    settings = get_settings()
    root = Path(settings.storage_local_root).resolve()

    try:
        local = storage.resolve_local_path(uri)
        if local is not None and local.is_file():
            return local
    except (OSError, ValueError):
        pass

    candidates: list[Path] = []
    if uri.startswith("file://"):
        candidates.append(Path(uri[7:]))
    elif not uri.startswith(("s3://", "http://", "https://")):
        candidates.append(root / uri.lstrip("/"))
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
            if resolved.is_file() and (resolved == root or root in resolved.parents):
                return resolved
        except OSError:
            continue
    return None


async def _ffmpeg_poster(
    source: str,
    output: Path,
    *,
    timestamp_sec: float,
    label: str,
) -> bool:
    """Extract one JPEG from a local path or remote HTTP(S) URL."""
    ffmpeg = find_ffmpeg()
    ts = max(0.05, float(timestamp_sec))
    common_tail = [
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-q:v",
        "4",
        "-vf",
        "scale='min(720,iw)':-2",
        str(output),
    ]
    # Prefer fast input seek. For short clips, fall back to first frame.
    code, _out, err = await _run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            source,
            *common_tail,
        ],
        label=label,
        expect_ok=False,
    )
    if code == 0 and output.is_file() and output.stat().st_size > 0:
        return True
    code, _out, err = await _run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            source,
            *common_tail,
        ],
        label=f"{label}-fallback",
        expect_ok=False,
    )
    if code == 0 and output.is_file() and output.stat().st_size > 0:
        return True
    log.warning(
        "video_poster_failed",
        source=source[:160],
        code=code,
        stderr=(err or "")[-400:],
    )
    return False


async def ensure_video_poster(
    uri: str,
    *,
    timestamp_sec: float = _DEFAULT_POSTER_TS,
) -> Path:
    """Return a cached JPEG path covering ``uri``, generating it if needed.

    Prefers FFmpeg reading the public CDN URL (range requests, no full download
    through the API). Falls back to a local file or a one-shot object download.
    Concurrent extractions are limited so asset-list opens cannot stall media.
    """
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
        tmp_out = cache_path.with_name(cache_path.stem + ".partial.jpg")
        if tmp_out.exists():
            try:
                tmp_out.unlink()
            except OSError:
                pass

        async with _EXTRACT_SLOTS:
            # Re-check after waiting for a slot — another worker may have finished.
            if cache_path.is_file() and cache_path.stat().st_size > 0:
                return cache_path

            ok = False
            temp_path: Path | None = None
            try:
                # 1) Public CDN / HTTPS — FFmpeg seeks without pulling the whole file
                # into the API process.
                remote = public_url(raw)
                if remote:
                    ok = await _ffmpeg_poster(
                        remote,
                        tmp_out,
                        timestamp_sec=timestamp_sec,
                        label="video-poster-cdn",
                    )

                # 2) Local disk copy when available.
                if not ok:
                    local = _local_video_path(raw)
                    if local is not None:
                        ok = await _ffmpeg_poster(
                            str(local),
                            tmp_out,
                            timestamp_sec=timestamp_sec,
                            label="video-poster-local",
                        )

                # 3) Presigned object URL — FFmpeg seeks over HTTP range
                # requests without pulling the object through this process.
                if not ok:
                    presign = getattr(get_storage(), "presign_get_url", None)
                    if callable(presign):
                        try:
                            signed = presign(raw, expires_in=600)
                        except Exception:  # noqa: BLE001
                            signed = None
                        if isinstance(signed, str) and signed.startswith(
                            ("http://", "https://")
                        ):
                            ok = await _ffmpeg_poster(
                                signed,
                                tmp_out,
                                timestamp_sec=timestamp_sec,
                                label="video-poster-presigned",
                            )

                # 4) Last resort: stream the object to a temp file in chunks
                # (never buffer a whole video in memory).
                if not ok:
                    temp_path = await _stream_video_to_temp(raw)
                    ok = await _ffmpeg_poster(
                        str(temp_path),
                        tmp_out,
                        timestamp_sec=timestamp_sec,
                        label="video-poster-download",
                    )

                if not ok or not tmp_out.is_file() or tmp_out.stat().st_size <= 0:
                    raise RuntimeError("failed to extract video poster")
                tmp_out.replace(cache_path)
            finally:
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                if tmp_out.exists() and tmp_out != cache_path:
                    try:
                        tmp_out.unlink(missing_ok=True)
                    except OSError:
                        pass

        return cache_path
