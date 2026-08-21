"""Serve media artifacts for dashboard preview (local / S3 / R2)."""

from __future__ import annotations

import asyncio
import mimetypes
import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, unquote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import ensure_uri_access, get_authorized_job
from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.db.models import Artifact
from boombuble.media.posters import ensure_video_poster
from boombuble.media.uri_resolver import is_private_object_url, public_url
from boombuble.storage import get_storage
from boombuble.storage.base import ObjectStream, parse_range_header

router = APIRouter(prefix="/api/v1", tags=["media"])

_SAFE_DOWNLOAD_NAME = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")
# Storage keys are content-addressed / versioned, so media bodies are
# effectively immutable and safe to cache for a year.
_MEDIA_CACHE_CONTROL = "private, max-age=31536000, immutable"
_PRESIGN_REDIRECT_CACHE_CONTROL = "private, max-age=300"
_PRESIGN_TTL_SECONDS = 3600


def _guess_media_type(path: Path) -> str:
    mt, _ = mimetypes.guess_type(str(path))
    if mt:
        return mt
    ext = path.suffix.lower()
    return {
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".json": "application/json",
        ".pdf": "application/pdf",
        ".html": "text/html",
        ".htm": "text/html",
        ".md": "text/markdown",
        ".markdown": "text/markdown",
        ".csv": "text/csv",
        ".srt": "application/x-subrip",
        ".txt": "text/plain",
    }.get(ext, "application/octet-stream")


def _media_type_for_uri(uri: str) -> str:
    return _guess_media_type(Path(uri.split("?")[0]))


def _safe_download_name(name: str | None, *, fallback: str) -> str:
    raw = (name or "").strip() or fallback
    cleaned = _SAFE_DOWNLOAD_NAME.sub("-", raw).strip(".-") or fallback
    return cleaned[:180]


def _content_disposition(filename: str, *, attachment: bool) -> str:
    disposition = "attachment" if attachment else "inline"
    # ASCII fallback + RFC 5987 for non-ASCII titles (Chinese node names, etc.).
    path = Path(filename)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("._") or "download"
    suffix = path.suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", path.suffix or "") else ""
    ascii_name = f"{stem}{suffix}"
    encoded = quote(filename, safe="")
    return f'{disposition}; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded}'


async def _serve_uri(
    uri: str,
    *,
    as_download: bool = False,
    download_name: str | None = None,
    request: Request | None = None,
) -> Response:
    """Serve a storage URI: local file, presigned/CDN redirect, or stream.

    Fast paths avoid proxying bytes through this process whenever possible:

    - already-public remote URIs 302 straight to the CDN;
    - object-store URIs 302 to a short-lived presigned URL so the browser
      fetches from OSS/R2 directly (native Range/CDN support);
    - local files stream via ``FileResponse``;
    - everything else streams chunk-by-chunk from storage in a worker thread
      (never buffered whole in memory, Range supported).

    When ``as_download`` is true, always stream through the API with
    ``Content-Disposition: attachment`` so the browser saves a file instead of
    following a redirect that often opens a new media tab.
    """
    # A configured object-storage custom domain may still point at a private
    # bucket (or lose its public access later). Browser previews must therefore
    # keep authenticated s3:// / R2 objects on this same-origin route and read
    # them with the configured storage credentials. Only already-public remote
    # HTTPS URIs are safe to redirect directly.
    if (
        not as_download
        and uri.startswith(("http://", "https://"))
        and not is_private_object_url(uri)
    ):
        public = public_url(uri)
        if public:
            return RedirectResponse(
                public,
                status_code=302,
                headers={"Cache-Control": _PRESIGN_REDIRECT_CACHE_CONTROL},
            )

    fallback_name = Path(uri.split("?")[0]).name or ("download.bin" if as_download else "media")
    filename = _safe_download_name(download_name, fallback=fallback_name)
    if_none_match = request.headers.get("if-none-match") if request else None
    range_header = request.headers.get("range") if request and not as_download else None

    disposition = _content_disposition(filename, attachment=as_download)

    try:
        path = _resolve_safe_path(uri)
        etag = _etag_for_path(path)
        base_headers = {
            "Cache-Control": _MEDIA_CACHE_CONTROL,
            "ETag": etag,
            "Accept-Ranges": "bytes",
        }
        if if_none_match and _etag_matches(if_none_match, etag):
            return Response(
                status_code=304,
                headers={"Cache-Control": _MEDIA_CACHE_CONTROL, "ETag": etag},
            )
        if as_download:
            # Starlette sets Content-Disposition from filename + type; keep
            # headers free of a second disposition field.
            return FileResponse(
                path,
                media_type=_guess_media_type(path),
                filename=filename,
                content_disposition_type="attachment",
                headers=base_headers,
            )
        # Inline preview for <video>/<img>. Starlette defaults to attachment
        # whenever filename= is set, which some browsers refuse to paint as a
        # media subresource (pure-black video frames in the assets grid).
        return FileResponse(
            path,
            media_type=_guess_media_type(path),
            filename=path.name,
            content_disposition_type="inline",
            headers={**base_headers, "Content-Disposition": disposition},
        )
    except (HTTPException, OSError, ValueError):
        pass

    storage = get_storage()

    # Object storage (s3/r2): redirect the browser to a presigned URL so media
    # bytes flow straight from OSS/R2 (native Range seeking, CDN edge caching)
    # instead of being proxied through this process.
    if not as_download:
        presign = getattr(storage, "presign_get_url", None)
        if callable(presign):
            try:
                signed = presign(uri, expires_in=_PRESIGN_TTL_SECONDS)
            except Exception:  # noqa: BLE001
                signed = None
            if isinstance(signed, str) and signed.startswith(("http://", "https://")):
                return RedirectResponse(
                    signed,
                    status_code=302,
                    headers={"Cache-Control": _PRESIGN_REDIRECT_CACHE_CONTROL},
                )

    # Same-origin streaming fallback: chunked transfer in a worker thread with
    # Range support so <video> can seek without downloading the whole object.
    open_stream = getattr(storage, "open_stream", None)
    if callable(open_stream):
        parsed_range = parse_range_header(range_header)
        try:
            stream = await asyncio.to_thread(
                open_stream,
                uri,
                start=parsed_range[0] if parsed_range else None,
                end=parsed_range[1] if parsed_range else None,
            )
            if not isinstance(stream, ObjectStream):
                raise TypeError("storage backend returned an unsupported stream")
        except ValueError as exc:
            if parsed_range:
                raise HTTPException(status_code=416, detail=str(exc)) from exc
            raise HTTPException(status_code=404, detail=f"media not found: {exc}") from exc
        except (HTTPException, OSError, TypeError) as exc:
            if isinstance(exc, HTTPException):
                raise
            stream = None  # type: ignore[assignment]

        if stream is not None:
            if (
                if_none_match
                and stream.etag
                and _etag_matches(if_none_match, stream.etag)
            ):
                return Response(
                    status_code=304,
                    headers={
                        "Cache-Control": _MEDIA_CACHE_CONTROL,
                        "ETag": stream.etag,
                    },
                )
            return _streaming_media_response(
                stream,
                uri,
                disposition=disposition,
            )

    # Last resort: read the whole object (legacy backends / tiny payloads).
    try:
        data = await storage.get_bytes(uri)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"media not found: {exc}") from exc
    headers = {"Cache-Control": _MEDIA_CACHE_CONTROL}
    headers["Content-Disposition"] = disposition
    return Response(
        content=data,
        media_type=_media_type_for_uri(uri),
        headers=headers,
    )


def _etag_for_path(path: Path) -> str:
    stat = path.stat()
    return f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'


def _etag_matches(if_none_match: str, etag: str) -> bool:
    return any(candidate.strip() == etag for candidate in if_none_match.split(","))


def _streaming_media_response(
    stream: ObjectStream,
    uri: str,
    *,
    disposition: str,
) -> Response:
    def iter_chunks() -> Iterator[bytes]:
        yield from stream.chunks

    headers = {
        "Cache-Control": _MEDIA_CACHE_CONTROL,
        "Accept-Ranges": "bytes",
        "Content-Disposition": disposition,
    }
    if stream.etag:
        headers["ETag"] = stream.etag
    length = stream.length
    if length is not None:
        headers["Content-Length"] = str(length)
    content_range = stream.content_range
    if content_range is None and stream.status == 206:
        # Local streams don't get a Content-Range from the backend; build one
        # so the 206 response stays spec-compliant for video players.
        total = stream.total_size if stream.total_size is not None else "*"
        content_range = f"bytes {stream.start}-{stream.end}/{total}"
    if content_range:
        headers["Content-Range"] = content_range
    return StreamingResponse(
        iter_chunks(),
        status_code=stream.status,
        media_type=_media_type_for_uri(uri),
        headers=headers,
    )


def _resolve_safe_path(uri: str) -> Path:
    """Map storage URI / relative key to a path under the local storage root."""
    storage = get_storage()
    settings = get_settings()
    root = Path(settings.storage_local_root).resolve()

    path = storage.resolve_local_path(uri)
    if path is None:
        # bare relative key under storage root
        if uri.startswith("file://"):
            path = Path(urlparse(uri).path)
        elif uri.startswith("http://") or uri.startswith("https://"):
            raise HTTPException(status_code=400, detail="remote URLs are not proxied here")
        else:
            path = root / uri.lstrip("/")

    path = path.resolve()
    if path != root and root not in path.parents:
        raise HTTPException(status_code=403, detail="path outside storage root")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return path


@router.get(
    "/video-jobs/{job_id}/artifacts/{artifact_id}/content",
    summary="读取项目产物内容",
    description="按项目和产物 ID 返回图片、视频、音频或文本文件；可能直接流式响应或重定向到 CDN。",
    response_class=Response,
    responses={
        200: {
            "description": "产物二进制内容",
            "content": {"application/octet-stream": {}},
        },
        302: {"description": "重定向到公共媒体 URL"},
        400: {"description": "项目或产物 ID 格式错误"},
        404: {"description": "项目或产物不存在"},
    },
)
async def get_artifact_content(
    job_id: str,
    artifact_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    download: Annotated[
        bool,
        Query(description="为 true 时强制本地下载（attachment，不 302 到 CDN）"),
    ] = False,
    filename: Annotated[
        str | None,
        Query(description="下载时使用的文件名（可选）"),
    ] = None,
) -> Response:
    """Stream an artifact file for in-browser image/video/audio preview."""
    try:
        jid = uuid.UUID(job_id)
        aid = uuid.UUID(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid id") from exc

    await get_authorized_job(session, jid, user, with_details=False)

    art = await session.scalar(
        select(Artifact).where(Artifact.id == aid, Artifact.job_id == jid)
    )
    if art is None:
        raise HTTPException(status_code=404, detail="artifact not found")

    await ensure_uri_access(session, art.uri, user)
    return await _serve_uri(
        art.uri,
        as_download=download,
        download_name=filename,
        request=request,
    )


@router.get(
    "/media",
    summary="按存储 URI 读取媒体",
    description="读取 file://、S3/R2 URI 或存储根目录下的相对路径，用作控制台媒体预览代理。",
    response_class=Response,
    responses={
        200: {
            "description": "媒体二进制内容",
            "content": {"application/octet-stream": {}},
        },
        302: {"description": "重定向到公共媒体 URL"},
        400: {"description": "URI 为空或不支持"},
        403: {"description": "路径越过存储根目录"},
        404: {"description": "媒体不存在"},
    },
)
async def get_media_by_uri(
    uri: Annotated[str, Query(description="file:// URI or storage-relative key")],
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    download: Annotated[
        bool,
        Query(description="为 true 时强制本地下载（attachment，不 302 到 CDN）"),
    ] = False,
    filename: Annotated[
        str | None,
        Query(description="下载时使用的文件名（可选）"),
    ] = None,
) -> Response:
    """Serve a storage file by URI (dashboard fallback)."""
    raw = unquote(uri or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="uri required")
    await ensure_uri_access(session, raw, user)
    return await _serve_uri(
        raw,
        as_download=download,
        download_name=filename,
        request=request,
    )


@router.get(
    "/media/poster",
    summary="视频封面帧",
    description=(
        "从视频中抽取一帧 JPEG 用作资产列表封面。"
        "结果按 URI 缓存到本地 storage；避免浏览器在跨域 CDN 上抓帧失败。"
    ),
    response_class=Response,
    responses={
        200: {
            "description": "JPEG 封面",
            "content": {"image/jpeg": {}},
        },
        400: {"description": "URI 为空"},
        404: {"description": "视频不存在或无法抽帧"},
    },
)
async def get_media_poster(
    uri: Annotated[str, Query(description="file:// / s3:// URI or storage-relative key")],
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> Response:
    """Return a cached JPEG still for a video URI (asset-grid covers)."""
    raw = unquote(uri or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="uri required")
    await ensure_uri_access(session, raw, user)
    try:
        path = await ensure_video_poster(raw)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=404, detail=f"poster unavailable: {exc}"
        ) from exc
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"{path.stem}.jpg",
        content_disposition_type="inline",
        headers={"Cache-Control": "private, max-age=86400"},
    )
