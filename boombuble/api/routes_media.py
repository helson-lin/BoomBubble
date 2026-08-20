"""Serve media artifacts for dashboard preview (local / S3 / R2)."""

from __future__ import annotations

import mimetypes
import re
import uuid
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, unquote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import ensure_uri_access, get_authorized_job
from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.media.posters import ensure_video_poster
from boombuble.media.uri_resolver import public_url
from boombuble.orchestrator.service import OrchestratorService
from boombuble.storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["media"])

_SAFE_DOWNLOAD_NAME = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")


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


def _is_configured_storage_url(uri: str) -> bool:
    """Whether an HTTPS URI points at our possibly-private object domain."""
    configured = (get_settings().storage_public_base_url or "").strip().rstrip("/")
    return bool(configured) and uri.split("?", 1)[0].startswith(f"{configured}/")


async def _serve_uri(
    uri: str,
    *,
    as_download: bool = False,
    download_name: str | None = None,
) -> Response:
    """Serve a storage URI: local file, public CDN redirect, or backend stream.

    When ``as_download`` is true, always stream through the API with
    ``Content-Disposition: attachment`` so the browser saves a file instead of
    following a CDN redirect that often opens a new media tab.
    """
    # A configured object-storage custom domain may still point at a private
    # bucket (or lose its public access later). Browser previews must therefore
    # keep authenticated s3:// / R2 objects on this same-origin route and read
    # them with the configured storage credentials. Only already-public remote
    # HTTPS URIs are safe to redirect directly.
    if (
        not as_download
        and uri.startswith(("http://", "https://"))
        and not _is_configured_storage_url(uri)
    ):
        public = public_url(uri)
        if public:
            return RedirectResponse(public, status_code=302)

    fallback_name = Path(uri.split("?")[0]).name or ("download.bin" if as_download else "media")
    filename = _safe_download_name(download_name, fallback=fallback_name)

    try:
        path = _resolve_safe_path(uri)
        headers = {"Cache-Control": "private, max-age=60"}
        if as_download:
            # Starlette sets Content-Disposition from filename + type; keep
            # headers free of a second disposition field.
            return FileResponse(
                path,
                media_type=_guess_media_type(path),
                filename=filename,
                content_disposition_type="attachment",
                headers=headers,
            )
        # Inline preview for <video>/<img>. Starlette defaults to attachment
        # whenever filename= is set, which some browsers refuse to paint as a
        # media subresource (pure-black video frames in the assets grid).
        return FileResponse(
            path,
            media_type=_guess_media_type(path),
            filename=path.name,
            content_disposition_type="inline",
            headers=headers,
        )
    except (HTTPException, OSError, ValueError):
        pass

    # Object storage (s3/r2) or download mode: stream from the backend so the
    # client can always form a same-origin blob download.
    try:
        data = await get_storage().get_bytes(uri)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"media not found: {exc}") from exc
    headers = {"Cache-Control": "private, max-age=60"}
    if as_download:
        headers["Content-Disposition"] = _content_disposition(filename, attachment=True)
    else:
        # Match FileResponse inline preview so streamed object-store bytes can
        # still be painted by <video>/<img> instead of treated as downloads.
        headers["Content-Disposition"] = _content_disposition(filename, attachment=False)
    return Response(
        content=data,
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

    orch = OrchestratorService(session)
    artifacts = await orch.list_artifacts(jid)
    art = next((a for a in artifacts if a.id == aid), None)
    if art is None:
        raise HTTPException(status_code=404, detail="artifact not found")

    await ensure_uri_access(session, art.uri, user)
    return await _serve_uri(art.uri, as_download=download, download_name=filename)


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
    return await _serve_uri(raw, as_download=download, download_name=filename)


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
