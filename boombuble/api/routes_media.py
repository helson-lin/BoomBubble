"""Serve media artifacts for dashboard preview (local / S3 / R2)."""

from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import ensure_uri_access, get_authorized_job
from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.media.uri_resolver import public_url
from boombuble.orchestrator.service import OrchestratorService
from boombuble.storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["media"])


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


async def _serve_uri(uri: str) -> Response:
    """Serve a storage URI: local file, public CDN redirect, or backend stream."""
    public = public_url(uri)
    if public:
        return RedirectResponse(public, status_code=302)

    try:
        path = _resolve_safe_path(uri)
        return FileResponse(
            path,
            media_type=_guess_media_type(path),
            filename=path.name,
            headers={"Cache-Control": "private, max-age=60"},
        )
    except (HTTPException, OSError, ValueError):
        pass

    # object storage (s3/r2) without a public domain: stream from the backend
    try:
        data = await get_storage().get_bytes(uri)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"media not found: {exc}") from exc
    return Response(
        content=data,
        media_type=_media_type_for_uri(uri),
        headers={"Cache-Control": "private, max-age=60"},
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
    return await _serve_uri(art.uri)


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
) -> Response:
    """Serve a storage file by URI (dashboard fallback)."""
    raw = unquote(uri or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="uri required")
    await ensure_uri_access(session, raw, user)
    return await _serve_uri(raw)
