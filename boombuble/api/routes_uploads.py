"""Upload product images + unified asset library (uploads + generated media)."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from PIL import Image, UnidentifiedImageError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import audit, ensure_project_access
from boombuble.api.deps import session_dep
from boombuble.assets import asset_kind, checksum_bytes, register_asset
from boombuble.config import get_settings
from boombuble.db.models import Artifact, Asset, ProjectMember, VideoJob
from boombuble.media.uri_resolver import consume_url
from boombuble.schemas.api import AssetItem, AssetListResponse
from boombuble.storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["uploads"])

_IMAGE_ALLOWED = {"image/jpeg", "image/png", "image/webp", "image/jpg"}
_VIDEO_ALLOWED = {"video/mp4", "video/webm", "video/quicktime"}
_IMAGE_MAX = 8 * 1024 * 1024
_VIDEO_MAX = 200 * 1024 * 1024
_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_VID_EXT = {".mp4", ".webm", ".mov"}


def _upload_kind(filename: str, content_type: str) -> str | None:
    ext = Path(filename).suffix.lower()
    if content_type in _IMAGE_ALLOWED or ext in {".jpg", ".jpeg", ".png", ".webp"}:
        return "image"
    if content_type in _VIDEO_ALLOWED or ext in _VID_EXT:
        return "video"
    return None


def _verify_video_header(raw: bytes, ext: str) -> bool:
    if ext == ".webm":
        return raw.startswith(b"\x1a\x45\xdf\xa3")
    return len(raw) >= 12 and raw[4:8] == b"ftyp"


def _media_url(uri: str, *, job_id: str | None = None, artifact_id: str | None = None) -> str:
    if uri.startswith("http://") or uri.startswith("https://"):
        return uri
    if job_id and artifact_id:
        return f"/api/v1/video-jobs/{job_id}/artifacts/{artifact_id}/content"
    return f"/api/v1/media?uri={quote(uri, safe='')}"


def _file_size(uri: str) -> int:
    storage = get_storage()
    try:
        path = storage.resolve_local_path(uri)
        if path and path.is_file():
            return int(path.stat().st_size)
    except (OSError, ValueError):
        # Asset metadata can outlive a storage migration or point at a remote
        # backend. Listing the library must not fail just because the local
        # adapter cannot resolve or stat that URI.
        return 0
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


@router.get(
    "/assets",
    response_model=AssetListResponse,
    summary="列出素材库",
    description="合并返回用户上传素材和各项目生成的图片、视频产物。",
    response_description="按时间倒序排列的素材列表及分类统计",
)
async def list_assets(
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    limit: int = Query(default=120, ge=1, le=300),
    kind: str | None = Query(default=None, description="image | video | all"),
) -> AssetListResponse:
    """List upload library + generated job media (videos linked to projects)."""
    items: list[AssetItem] = []
    kind_filter = (kind or "all").lower()

    user_id = uuid.UUID(user.id)
    stmt = select(Asset).options(
        selectinload(Asset.artifact).selectinload(Artifact.job).selectinload(VideoJob.project),
        selectinload(Asset.project),
    )
    if user.role != "admin":
        stmt = stmt.outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Asset.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active"),
        ).where(
            Asset.deleted_at.is_(None),
            or_(Asset.owner_user_id == user_id, ProjectMember.user_id.is_not(None)),
        )
    else:
        stmt = stmt.where(Asset.deleted_at.is_(None))
    if kind_filter in ("image", "video", "audio"):
        stmt = stmt.where(Asset.kind == kind_filter)
    stmt = stmt.order_by(Asset.created_at.desc()).limit(1000)
    result = await session.execute(stmt)
    assets = list(result.scalars().unique().all())

    for asset in assets:
        uri = asset.uri or ""
        if not uri:
            continue
        art = asset.artifact
        job = art.job if art is not None else None
        project_name = asset.project.name if asset.project is not None else None
        if not project_name and job is not None:
            brief = job.product_brief if isinstance(job.product_brief, dict) else {}
            project_name = str(brief.get("product_name") or job.product_id or "未命名项目")
        k = asset.kind or asset_kind(uri, art.artifact_type if art else None)
        meta = art.meta if art is not None and isinstance(art.meta, dict) else {}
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
        elif asset.source == "upload":
            label = "上传"
            name = asset.name
        else:
            label = "生图"
            name = summary[:40] if summary else fname

        items.append(
            AssetItem(
                id=str(asset.id),
                uri=uri,
                url=_media_url(
                    uri,
                    job_id=str(job.id) if job else None,
                    artifact_id=str(art.id) if art else None,
                ),
                name=name,
                kind=k,
                size_bytes=asset.size_bytes or _file_size(uri),
                created_at=asset.created_at,
                source=asset.source,
                job_id=str(job.id) if job else None,
                project_name=project_name,
                label=label,
                artifact_id=str(art.id) if art else None,
            )
        )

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


@router.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset(
    asset_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> None:
    """Soft-delete one asset from the user's asset library."""
    try:
        asset_uuid = uuid.UUID(asset_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid asset_id") from exc

    asset = await session.get(Asset, asset_uuid)
    if asset is None or asset.deleted_at is not None:
        raise HTTPException(status_code=404, detail="asset not found")

    user_id = uuid.UUID(user.id)
    if user.role != "admin" and asset.owner_user_id != user_id:
        if asset.project_id is None:
            raise HTTPException(status_code=404, detail="asset not found")
        await ensure_project_access(session, asset.project_id, user, write=True)

    asset.deleted_at = datetime.now(UTC)
    await audit(
        session,
        action="asset.delete",
        user=user,
        resource_type="asset",
        resource_id=asset.id,
        detail={"uri": asset.uri, "source": asset.source},
    )
    await session.commit()


@router.post(
    "/uploads/images",
    summary="上传参考图片",
    description=(
        "一次最多处理 10 张 JPEG、PNG 或 WebP 图片；单个文件最大 8 MiB。"
        "返回持久化 URI 和可供 Agent/模型消费的 URL。"
    ),
    response_description="上传后的 URI、URL、数量和存储后端",
    responses={
        400: {"description": "文件为空、类型不支持或超过大小限制"},
    },
)
async def upload_images(
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    files: list[UploadFile] = File(...),
    project_id: str | None = Form(default=None),
) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="no files")
    storage = get_storage()
    settings = get_settings()
    uris: list[str] = []
    target_project = None
    if project_id:
        try:
            target_project = await ensure_project_access(
                session, uuid.UUID(project_id), user, write=True
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid project_id") from exc

    for f in files[:10]:
        ctype = (f.content_type or "").lower()
        if ctype not in _IMAGE_ALLOWED and not (f.filename or "").lower().endswith(
            (".jpg", ".jpeg", ".png", ".webp")
        ):
            raise HTTPException(status_code=400, detail=f"unsupported type: {ctype}")
        raw = await f.read()
        if not raw:
            continue
        if len(raw) > _IMAGE_MAX:
            raise HTTPException(status_code=400, detail=f"file too large: {f.filename}")
        try:
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
                actual_format = (image.format or "").upper()
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(status_code=400, detail=f"invalid image: {f.filename}") from exc
        if actual_format not in {"JPEG", "PNG", "WEBP"}:
            raise HTTPException(
                status_code=400,
                detail=f"unsupported image format: {actual_format}",
            )
        ext = Path(f.filename or "img.jpg").suffix.lower() or ".jpg"
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
            ext = ".jpg"
        key = f"uploads/{uuid.uuid4().hex}{ext}"
        uri = await storage.put_bytes(key, raw, content_type=ctype or "image/jpeg")
        asset = register_asset(
            session,
            uri=uri,
            name=f.filename or key.rsplit("/", 1)[-1],
            source="upload",
            owner_user_id=uuid.UUID(user.id),
            project_id=target_project.id if target_project else None,
            original_filename=f.filename,
            mime_type=ctype or "image/jpeg",
            size_bytes=len(raw),
            checksum=checksum_bytes(raw),
        )
        await session.flush()
        await audit(
            session,
            action="asset.upload",
            user=user,
            resource_type="asset",
            resource_id=asset.id,
            detail={"project_id": str(target_project.id) if target_project else None},
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        uris.append(uri)

    if not uris:
        raise HTTPException(status_code=400, detail="empty uploads")

    await session.commit()

    return {
        "uris": uris,
        # Consumable URLs for LLM / Agent / external APIs (CDN URL preferred,
        # same-origin API proxy otherwise).
        "urls": [consume_url(uri, request_base=str(request.base_url)) for uri in uris],
        "count": len(uris),
        "storage": settings.storage_backend,
    }


@router.post(
    "/uploads/media",
    summary="上传画布图片或视频",
    description=(
        "用于拖放导入画布素材。支持 JPEG、PNG、WebP、MP4、WebM 和 MOV；"
        "图片最大 8 MiB，视频最大 200 MiB。"
    ),
    response_description="上传后的媒体条目、URI 和消费 URL",
    responses={400: {"description": "文件为空、类型不支持、内容无效或超过大小限制"}},
)
async def upload_canvas_media(
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    files: list[UploadFile] = File(...),
    project_id: str | None = Form(default=None),
) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="no files")

    target_project = None
    if project_id:
        try:
            target_project = await ensure_project_access(
                session, uuid.UUID(project_id), user, write=True
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid project_id") from exc

    storage = get_storage()
    settings = get_settings()
    items: list[dict[str, str]] = []
    for upload in files[:10]:
        filename = upload.filename or "media"
        content_type = (upload.content_type or "").lower()
        kind = _upload_kind(filename, content_type)
        if not kind:
            raise HTTPException(
                status_code=400,
                detail=f"unsupported type: {content_type or filename}",
            )

        raw = await upload.read()
        if not raw:
            continue
        maximum = _IMAGE_MAX if kind == "image" else _VIDEO_MAX
        if len(raw) > maximum:
            raise HTTPException(status_code=400, detail=f"file too large: {filename}")

        ext = Path(filename).suffix.lower()
        if kind == "image":
            try:
                with Image.open(io.BytesIO(raw)) as image:
                    image.verify()
                    actual_format = (image.format or "").upper()
            except (UnidentifiedImageError, OSError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"invalid image: {filename}"
                ) from exc
            if actual_format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(
                    status_code=400,
                    detail=f"unsupported image format: {actual_format}",
                )
            if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                ext = ".jpg"
            stored_type = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
                "WEBP": "image/webp",
            }[actual_format]
        else:
            if ext not in _VID_EXT:
                ext = ".webm" if content_type == "video/webm" else ".mp4"
            if not _verify_video_header(raw, ext):
                raise HTTPException(status_code=400, detail=f"invalid video: {filename}")
            stored_type = {
                ".webm": "video/webm",
                ".mov": "video/quicktime",
            }.get(ext, "video/mp4")

        key = f"uploads/{uuid.uuid4().hex}{ext}"
        uri = await storage.put_bytes(key, raw, content_type=stored_type)
        asset = register_asset(
            session,
            uri=uri,
            name=filename,
            source="upload",
            owner_user_id=uuid.UUID(user.id),
            project_id=target_project.id if target_project else None,
            original_filename=filename,
            mime_type=stored_type,
            size_bytes=len(raw),
            checksum=checksum_bytes(raw),
        )
        await session.flush()
        await audit(
            session,
            action="asset.upload",
            user=user,
            resource_type="asset",
            resource_id=asset.id,
            detail={
                "project_id": str(target_project.id) if target_project else None,
                "kind": kind,
            },
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        items.append(
            {
                "uri": uri,
                "url": consume_url(uri, request_base=str(request.base_url)),
                "kind": kind,
                "mime_type": stored_type,
                "name": filename,
            }
        )

    if not items:
        raise HTTPException(status_code=400, detail="empty uploads")

    await session.commit()
    return {
        "items": items,
        "uris": [item["uri"] for item in items],
        "urls": [item["url"] for item in items],
        "count": len(items),
        "storage": settings.storage_backend,
    }
