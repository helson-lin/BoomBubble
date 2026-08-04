"""Upload product images + unified asset library (uploads + generated media)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.db.models import Artifact, VideoJob
from boombuble.schemas.api import AssetItem, AssetListResponse
from boombuble.storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["uploads"])

_ALLOWED = {"image/jpeg", "image/png", "image/webp", "image/jpg"}
_MAX = 8 * 1024 * 1024
_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_VID_EXT = {".mp4", ".webm", ".mov"}


def _media_url(uri: str, *, job_id: str | None = None, artifact_id: str | None = None) -> str:
    if uri.startswith("http://") or uri.startswith("https://"):
        return uri
    if job_id and artifact_id:
        return f"/api/v1/video-jobs/{job_id}/artifacts/{artifact_id}/content"
    return f"/api/v1/media?uri={quote(uri, safe='')}"


def _file_size(uri: str) -> int:
    storage = get_storage()
    path = storage.resolve_local_path(uri)
    if path and path.is_file():
        return int(path.stat().st_size)
    return 0


def _kind_from_uri(uri: str) -> str:
    low = uri.lower().split("?")[0]
    for ext in _VID_EXT:
        if low.endswith(ext):
            return "video"
    for ext in _IMG_EXT:
        if low.endswith(ext):
            return "image"
    return "other"


def _video_label(uri: str, summary: str = "") -> str:
    name = Path(uri.split("?")[0]).name.lower()
    if "final" in name:
        return "成片"
    if name.startswith("clip_") or "clip" in name:
        return "片段"
    if summary and "成片" in summary:
        return "成片"
    if summary and "片段" in summary:
        return "片段"
    return "视频"


@router.get("/assets", response_model=AssetListResponse)
async def list_assets(
    session: Annotated[AsyncSession, Depends(session_dep)],
    limit: int = Query(default=120, ge=1, le=300),
    kind: str | None = Query(default=None, description="image | video | all"),
) -> AssetListResponse:
    """List upload library + generated job media (videos linked to projects)."""
    settings = get_settings()
    root = Path(settings.storage_local_root).resolve()
    items: list[AssetItem] = []
    kind_filter = (kind or "all").lower()

    # 1) Global uploads/
    uploads = root / "uploads"
    if uploads.is_dir():
        files = sorted(
            [p for p in uploads.iterdir() if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for p in files:
            ext = p.suffix.lower()
            if ext in _IMG_EXT:
                k = "image"
            elif ext in _VID_EXT:
                k = "video"
            else:
                continue
            if kind_filter in ("image", "video") and k != kind_filter:
                continue
            uri = f"file://{p.resolve()}"
            st = p.stat()
            items.append(
                AssetItem(
                    id=f"upload:{p.name}",
                    uri=uri,
                    url=_media_url(uri),
                    name=p.name,
                    kind=k,
                    size_bytes=int(st.st_size),
                    created_at=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
                    source="upload",
                    job_id=None,
                    project_name=None,
                    label="上传",
                    artifact_id=None,
                )
            )

    # 2) Generated artifacts from jobs (video + cover images)
    stmt = (
        select(Artifact)
        .options(selectinload(Artifact.job))
        .order_by(Artifact.created_at.desc())
        .limit(400)
    )
    result = await session.execute(stmt)
    arts = list(result.scalars().all())

    seen_uris: set[str] = {i.uri for i in items}
    for art in arts:
        uri = art.uri or ""
        if not uri or uri in seen_uris:
            continue
        k = _kind_from_uri(uri)
        # Skip non-media (json placeholders registered as video type)
        if k == "other":
            continue
        if art.artifact_type == "video" and k != "video":
            continue
        if kind_filter in ("image", "video") and k != kind_filter:
            continue
        # Prefer real media types: cover/timeline images ok if image ext
        if art.artifact_type not in ("video", "cover", "audio") and k != "video":
            # still allow generated images under images/ path
            if "/images/" not in uri and "/refs/" not in uri and "/video/" not in uri:
                continue

        job = art.job
        job_id = str(job.id) if job else None
        brief = job.product_brief if job and isinstance(job.product_brief, dict) else {}
        project_name = (
            str(brief.get("product_name") or (job.product_id if job else "") or "未命名项目")
            if job
            else None
        )
        meta = art.meta if isinstance(art.meta, dict) else {}
        summary = str(meta.get("summary") or "")
        fname = Path(uri.split("?")[0]).name
        if k == "video":
            label = _video_label(uri, summary)
            name = f"{project_name or '项目'} · {label}"
            if "final" not in fname.lower() and label == "片段":
                name = f"{project_name or '项目'} · {fname}"
        elif "/refs/" in uri:
            label = "参考图"
            name = f"{project_name or '项目'} · 参考图"
        else:
            label = "生图"
            name = summary[:40] if summary else fname

        items.append(
            AssetItem(
                id=f"art:{art.id}",
                uri=uri,
                url=_media_url(uri, job_id=job_id, artifact_id=str(art.id)),
                name=name,
                kind=k,
                size_bytes=_file_size(uri),
                created_at=art.created_at,
                source="generated",
                job_id=job_id,
                project_name=project_name,
                label=label,
                artifact_id=str(art.id),
            )
        )
        seen_uris.add(uri)

    # Sort: newest first; final videos slightly preferred when same second
    def _sort_key(a: AssetItem) -> tuple:
        ts = a.created_at.timestamp() if a.created_at else 0.0
        boost = 1 if (a.label == "成片") else 0
        return (-ts, -boost)

    items.sort(key=_sort_key)
    capped = items[:limit]
    video_count = sum(1 for a in items if a.kind == "video")
    image_count = sum(1 for a in items if a.kind == "image")
    return AssetListResponse(
        assets=capped,
        total=len(items),
        video_count=video_count,
        image_count=image_count,
    )


@router.post("/uploads/images")
async def upload_images(files: list[UploadFile] = File(...)) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="no files")
    storage = get_storage()
    settings = get_settings()
    uris: list[str] = []

    for f in files[:10]:
        ctype = (f.content_type or "").lower()
        if ctype not in _ALLOWED and not (f.filename or "").lower().endswith(
            (".jpg", ".jpeg", ".png", ".webp")
        ):
            raise HTTPException(status_code=400, detail=f"unsupported type: {ctype}")
        raw = await f.read()
        if not raw:
            continue
        if len(raw) > _MAX:
            raise HTTPException(status_code=400, detail=f"file too large: {f.filename}")
        ext = Path(f.filename or "img.jpg").suffix.lower() or ".jpg"
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
            ext = ".jpg"
        key = f"uploads/{uuid.uuid4().hex}{ext}"
        uri = await storage.put_bytes(key, raw, content_type=ctype or "image/jpeg")
        uris.append(uri)

    if not uris:
        raise HTTPException(status_code=400, detail="empty uploads")

    return {
        "uris": uris,
        "count": len(uris),
        "storage": settings.storage_backend,
    }
