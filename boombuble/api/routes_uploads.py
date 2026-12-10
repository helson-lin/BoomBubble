"""Upload product images + unified asset library (uploads + generated media)."""

from __future__ import annotations

import asyncio
import io
import tempfile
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
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import (
    READ_ROLES,
    audit,
    ensure_project_access,
    ensure_uri_access,
)
from boombuble.api.deps import session_dep
from boombuble.assets import asset_kind, checksum_bytes, register_asset
from boombuble.config import get_settings
from boombuble.db.models import Artifact, Asset, ProjectMember, VideoJob
from boombuble.media.keyframes import extract_representative_keyframes
from boombuble.media.uri_resolver import consume_url, is_private_object_url
from boombuble.schemas.api import AssetItem, AssetListResponse
from boombuble.storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["uploads"])

_IMAGE_ALLOWED = {"image/jpeg", "image/png", "image/webp", "image/jpg"}
_VIDEO_ALLOWED = {"video/mp4", "video/webm", "video/quicktime"}
_AUDIO_ALLOWED = {"audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/mp4", "audio/x-m4a"}
_IMAGE_MAX = 8 * 1024 * 1024
_AUDIO_MAX = 50 * 1024 * 1024
_VIDEO_MAX = 200 * 1024 * 1024
_DOCUMENT_MAX = 20 * 1024 * 1024
_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_VID_EXT = {".mp4", ".webm", ".mov"}
_AUD_EXT = {".mp3", ".wav", ".m4a"}
_DOCUMENT_MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".html": "text/html",
    ".htm": "text/html",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".csv": "text/csv",
}


class ExtractVideoKeyframesRequest(BaseModel):
    uri: str = Field(min_length=1, max_length=2048)
    project_id: uuid.UUID | None = None
    max_frames: int = Field(default=6, ge=1, le=12)


def _upload_kind(filename: str, content_type: str) -> str | None:
    ext = Path(filename).suffix.lower()
    if content_type in _IMAGE_ALLOWED or ext in {".jpg", ".jpeg", ".png", ".webp"}:
        return "image"
    if content_type in _VIDEO_ALLOWED or ext in _VID_EXT:
        return "video"
    if content_type in _AUDIO_ALLOWED or ext in _AUD_EXT:
        return "audio"
    return None


def _attachment_kind(filename: str, content_type: str) -> str | None:
    ext = Path(filename).suffix.lower()
    if content_type in _IMAGE_ALLOWED or ext in {".jpg", ".jpeg", ".png", ".webp"}:
        return "image"
    if ext in _DOCUMENT_MIME_BY_EXT:
        return "document"
    return None


def _validate_document(raw: bytes, filename: str, _content_type: str) -> str:
    ext = Path(filename).suffix.lower()
    stored_type = _DOCUMENT_MIME_BY_EXT.get(ext)
    if not stored_type:
        raise ValueError(f"unsupported document: {filename}")
    if stored_type == "application/pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValueError(f"invalid PDF: {filename}")
        return stored_type
    if b"\x00" in raw:
        raise ValueError(f"invalid text document: {filename}")
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ValueError(f"invalid text encoding: {filename}") from exc
    return stored_type


def _verify_video_header(raw: bytes, ext: str) -> bool:
    if ext == ".webm":
        return raw.startswith(b"\x1a\x45\xdf\xa3")
    return len(raw) >= 12 and raw[4:8] == b"ftyp"


def _verify_audio_header(raw: bytes, ext: str) -> bool:
    """Reject renamed non-audio files while accepting common uploaded audio."""
    if ext == ".wav":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    if ext == ".m4a":
        return len(raw) >= 12 and raw[4:8] == b"ftyp"
    if ext == ".mp3":
        return raw.startswith(b"ID3") or (
            len(raw) >= 2 and raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0
        )
    return False


def _verify_image_format_sync(raw: bytes) -> str:
    """PIL header verify (CPU-bound; call via ``asyncio.to_thread``).

    Raises PIL errors for corrupt images and ``ValueError`` for unsupported
    formats so callers can map each to its original API error message.
    """

    with Image.open(io.BytesIO(raw)) as image:
        image.verify()
        actual_format = (image.format or "").upper()
    if actual_format not in {"JPEG", "PNG", "WEBP"}:
        raise ValueError(f"unsupported image format: {actual_format}")
    return actual_format


async def _verify_image_format(raw: bytes) -> str:
    return await asyncio.to_thread(_verify_image_format_sync, raw)


def _media_url(uri: str, *, job_id: str | None = None, artifact_id: str | None = None) -> str:
    # The configured OSS hostname can be a private bucket alias. Returning it
    # directly makes the browser fetch it anonymously and may also expose a
    # certificate/hostname mismatch. Keep those objects on the authenticated
    # same-origin media proxy, just like s3:// and file:// URIs.
    if (uri.startswith("http://") or uri.startswith("https://")) and not is_private_object_url(uri):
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
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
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
    if user.role != "admin":
        if asset.project_id is not None:
            await ensure_project_access(session, asset.project_id, user, write=True)
        elif asset.owner_user_id != user_id:
            raise HTTPException(status_code=404, detail="asset not found")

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
            await _verify_image_format(raw)
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(status_code=400, detail=f"invalid image: {f.filename}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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
    "/uploads/attachments",
    summary="上传 Agent 附件",
    description=(
        "支持 JPEG、PNG、WebP、PDF、HTML、Markdown、TXT、JSON 和 CSV；"
        "一次最多 10 个文件，图片最大 8 MiB，文档最大 20 MiB。"
    ),
    responses={400: {"description": "文件为空、格式不支持、内容无效或超过大小限制"}},
)
async def upload_agent_attachments(
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    files: list[UploadFile] = File(...),
    project_id: str | None = Form(default=None),
) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="no files")
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="too many files (maximum 10)")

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
    for upload in files:
        filename = upload.filename or "attachment"
        content_type = (upload.content_type or "").lower()
        kind = _attachment_kind(filename, content_type)
        if not kind:
            raise HTTPException(
                status_code=400,
                detail=f"unsupported attachment: {filename}",
            )
        raw = await upload.read()
        if not raw:
            continue
        maximum = _IMAGE_MAX if kind == "image" else _DOCUMENT_MAX
        if len(raw) > maximum:
            raise HTTPException(status_code=400, detail=f"file too large: {filename}")

        ext = Path(filename).suffix.lower()
        if kind == "image":
            try:
                actual_format = await _verify_image_format(raw)
            except (UnidentifiedImageError, OSError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"invalid image: {filename}"
                ) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            stored_type = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
                "WEBP": "image/webp",
            }[actual_format]
            if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[actual_format]
        elif kind == "audio":
            if ext not in _AUD_EXT:
                ext = ".mp3"
            if not _verify_audio_header(raw, ext):
                raise HTTPException(status_code=400, detail=f"invalid audio: {filename}")
            stored_type = {
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
            }.get(ext, "audio/mpeg")
        else:
            try:
                stored_type = _validate_document(raw, filename, content_type)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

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
            metadata={"attachment_kind": kind},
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
                "url": _media_url(uri),
                "name": filename,
                "mime_type": stored_type,
                "kind": kind,
            }
        )

    if not items:
        raise HTTPException(status_code=400, detail="empty uploads")
    await session.commit()
    return {
        "items": items,
        "count": len(items),
        "storage": settings.storage_backend,
    }


@router.post(
    "/uploads/media",
    summary="上传画布图片或视频",
    description=(
        "用于拖放导入画布素材。支持 JPEG、PNG、WebP、MP3、WAV、M4A、MP4、WebM 和 MOV；"
        "图片最大 8 MiB，音频最大 50 MiB，视频最大 200 MiB。"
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
        maximum = {"image": _IMAGE_MAX, "audio": _AUDIO_MAX}.get(kind, _VIDEO_MAX)
        if len(raw) > maximum:
            raise HTTPException(status_code=400, detail=f"file too large: {filename}")

        ext = Path(filename).suffix.lower()
        if kind == "image":
            try:
                actual_format = await _verify_image_format(raw)
            except (UnidentifiedImageError, OSError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"invalid image: {filename}"
                ) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                ext = ".jpg"
            stored_type = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
                "WEBP": "image/webp",
            }[actual_format]
        elif kind == "audio":
            if ext not in _AUD_EXT:
                ext = ".mp3"
            if not _verify_audio_header(raw, ext):
                raise HTTPException(status_code=400, detail=f"invalid audio: {filename}")
            stored_type = {
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
            }.get(ext, "audio/mpeg")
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


@router.post(
    "/uploads/video-keyframes",
    summary="提取视频关键帧",
    description="从已保存且有权限访问的视频中提取代表帧，并登记为图片素材。",
    response_description="按时间顺序返回提取出的图片素材和时间点",
    responses={
        400: {"description": "视频来源无效、无法读取或不受支持"},
        404: {"description": "视频或项目不存在，或当前用户无权访问"},
        422: {"description": "视频无法解码或没有可提取画面"},
    },
)
async def extract_video_keyframes(
    body: ExtractVideoKeyframesRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict:
    source_uri = body.uri.strip()
    if source_uri.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="请先将视频保存到素材库再提取关键帧")
    await ensure_uri_access(session, source_uri, user)

    source_project_id = await session.scalar(
        select(Asset.project_id).where(
            Asset.uri == source_uri,
            Asset.deleted_at.is_(None),
        )
    )
    if source_project_id is None:
        source_project_id = await session.scalar(
            select(VideoJob.project_id)
            .join(Artifact, Artifact.job_id == VideoJob.id)
            .where(Artifact.uri == source_uri)
        )

    source_project = None
    if source_project_id is not None:
        source_project = await ensure_project_access(
            session, source_project_id, user, write=True
        )
    target_project = None
    target_project_id = body.project_id or source_project_id
    if target_project_id == source_project_id:
        target_project = source_project
    elif target_project_id is not None:
        target_project = await ensure_project_access(
            session, target_project_id, user, write=True
        )

    storage = get_storage()
    try:
        local_path = storage.resolve_local_path(source_uri)
    except (OSError, ValueError):
        local_path = None

    batch_id = uuid.uuid4().hex
    items: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(prefix="boombuble-keyframes-") as temp_root:
        temp_dir = Path(temp_root)
        video_path = local_path if local_path and local_path.is_file() else None
        if video_path is None:
            try:
                source_bytes = await storage.get_bytes(source_uri)
            except (OSError, ValueError, RuntimeError) as exc:
                raise HTTPException(status_code=400, detail="无法读取视频素材") from exc
            suffix = Path(source_uri.split("?", 1)[0]).suffix.lower()
            input_path = temp_dir / f"source{suffix if suffix in _VID_EXT else '.mp4'}"
            await asyncio.to_thread(input_path.write_bytes, source_bytes)
            video_path = input_path

        try:
            frames = await extract_representative_keyframes(
                video_path,
                temp_dir / "frames",
                max_frames=body.max_frames,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

        for frame in frames:
            frame_bytes = await asyncio.to_thread(frame.path.read_bytes)
            storage_key = f"keyframes/{batch_id}/{frame.path.name}"
            uri = await storage.put_file(storage_key, frame.path, content_type="image/jpeg")
            timestamp_label = f"{frame.timestamp_sec:.1f}".rstrip("0").rstrip(".")
            name = f"关键帧 {frame.index:02d} · {timestamp_label}s.jpg"
            asset = register_asset(
                session,
                uri=uri,
                name=name,
                source="keyframe",
                owner_user_id=uuid.UUID(user.id),
                project_id=target_project.id if target_project else None,
                original_filename=frame.path.name,
                mime_type="image/jpeg",
                size_bytes=len(frame_bytes),
                checksum=checksum_bytes(frame_bytes),
                metadata={
                    "source_uri": source_uri,
                    "timestamp_sec": frame.timestamp_sec,
                    "frame_index": frame.index,
                },
            )
            await session.flush()
            items.append(
                {
                    "id": str(asset.id),
                    "uri": uri,
                    "url": consume_url(uri, request_base=str(request.base_url)),
                    "kind": "image",
                    "mime_type": "image/jpeg",
                    "name": name,
                    "timestamp_sec": frame.timestamp_sec,
                }
            )

    await audit(
        session,
        action="asset.keyframes.extract",
        user=user,
        resource_type="asset",
        resource_id=uuid.UUID(str(items[0]["id"])) if items else None,
        detail={
            "project_id": str(target_project.id) if target_project else None,
            "source_uri": source_uri,
            "count": len(items),
        },
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    await session.commit()
    return {
        "items": items,
        "count": len(items),
        "source_uri": source_uri,
    }
