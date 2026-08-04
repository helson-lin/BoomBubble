"""Serve local media artifacts for dashboard preview."""

from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.deps import session_dep
from boombuble.config import get_settings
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
        ".srt": "application/x-subrip",
        ".txt": "text/plain",
    }.get(ext, "application/octet-stream")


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
    if not str(path).startswith(str(root)):
        raise HTTPException(status_code=403, detail="path outside storage root")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return path


@router.get("/video-jobs/{job_id}/artifacts/{artifact_id}/content")
async def get_artifact_content(
    job_id: str,
    artifact_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> Response:
    """Stream an artifact file for in-browser image/video/audio preview."""
    try:
        jid = uuid.UUID(job_id)
        aid = uuid.UUID(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid id") from exc

    orch = OrchestratorService(session)
    job = await orch.get_job(jid, with_details=False)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

    artifacts = await orch.list_artifacts(jid)
    art = next((a for a in artifacts if a.id == aid), None)
    if art is None:
        raise HTTPException(status_code=404, detail="artifact not found")

    try:
        path = _resolve_safe_path(art.uri)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"resolve failed: {exc}") from exc

    return FileResponse(
        path,
        media_type=_guess_media_type(path),
        filename=path.name,
        headers={"Cache-Control": "private, max-age=60"},
    )


@router.get("/media")
async def get_media_by_uri(
    uri: Annotated[str, Query(description="file:// URI or storage-relative key")],
) -> Response:
    """Serve a local storage file by URI (dashboard fallback)."""
    raw = unquote(uri or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="uri required")
    path = _resolve_safe_path(raw)
    return FileResponse(
        path,
        media_type=_guess_media_type(path),
        filename=path.name,
        headers={"Cache-Control": "private, max-age=60"},
    )
