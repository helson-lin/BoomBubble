"""Asset registration and URI classification helpers."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from boombuble.config import get_settings
from boombuble.db.models import Artifact, Asset, VideoJob
from boombuble.storage.base import object_key_from_uri

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac"}
DOCUMENT_EXTENSIONS = {
    ".pdf",
    ".html",
    ".htm",
    ".md",
    ".markdown",
    ".txt",
    ".json",
    ".csv",
}


def asset_kind(uri: str, artifact_type: str | None = None) -> str:
    suffix = Path(uri.split("?", 1)[0]).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS or artifact_type == "video":
        return "video"
    if suffix in AUDIO_EXTENSIONS or artifact_type == "audio":
        return "audio"
    if suffix in DOCUMENT_EXTENSIONS:
        return "document"
    return "other"


def storage_key(uri: str) -> str | None:
    value = str(uri or "").strip()
    if not value:
        return None
    if value.startswith("file://"):
        root = Path(get_settings().storage_local_root).resolve()
        path = Path(value[7:]).resolve()
        try:
            return str(path.relative_to(root))
        except ValueError:
            return None
    settings = get_settings()
    if value.startswith(("s3://", "http://", "https://")):
        key = object_key_from_uri(
            value,
            bucket=settings.s3_bucket if settings.storage_backend == "s3" else settings.r2_bucket,
            endpoint_url=(
                settings.s3_endpoint_url
                if settings.storage_backend == "s3"
                else settings.r2_endpoint
            ),
            public_base_url=settings.storage_public_base_url,
        )
        return key or None
    return value.lstrip("/") or None


def checksum_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def register_asset(
    session,
    *,
    uri: str,
    name: str,
    source: str,
    owner_user_id=None,
    project_id=None,
    artifact_id=None,
    original_filename: str | None = None,
    mime_type: str | None = None,
    size_bytes: int = 0,
    checksum: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Asset:
    """Create the canonical DB record for a stored object."""

    row = Asset(
        owner_user_id=owner_user_id,
        project_id=project_id,
        artifact_id=artifact_id,
        source=source,
        kind=asset_kind(uri),
        name=name,
        original_filename=original_filename,
        uri=uri,
        storage_key=storage_key(uri),
        storage_backend=get_settings().storage_backend,
        mime_type=mime_type,
        size_bytes=size_bytes,
        checksum=checksum,
        meta=metadata or {},
    )
    session.add(row)
    return row


def artifact_name(artifact: Artifact, job: VideoJob | None = None) -> str:
    meta = artifact.meta if isinstance(artifact.meta, dict) else {}
    if meta.get("name"):
        return str(meta["name"])
    if job and isinstance(job.product_brief, dict):
        product_name = job.product_brief.get("product_name")
        if product_name:
            return f"{product_name} · {artifact.artifact_type}"
    return Path((artifact.uri or "artifact").split("?", 1)[0]).name or "生成产物"


async def register_artifact_asset(
    session, artifact: Artifact, job: VideoJob | None = None
) -> Asset:
    """Register an artifact in the canonical asset table exactly once."""

    existing = await session.scalar(select(Asset).where(Asset.artifact_id == artifact.id))
    if existing is not None:
        return existing
    # ORM instances may be expired after a transaction commit. Always load a
    # fresh project snapshot before deriving ownership/name so this helper is
    # safe in streaming and worker code paths.
    job = await session.scalar(
        select(VideoJob)
        .options(selectinload(VideoJob.project))
        .where(VideoJob.id == artifact.job_id)
    )
    project = getattr(job, "project", None) if job is not None else None
    row = register_asset(
        session,
        uri=artifact.uri,
        name=artifact_name(artifact, job),
        source="generated",
        owner_user_id=getattr(project, "owner_user_id", None),
        project_id=getattr(job, "project_id", None),
        artifact_id=artifact.id,
        mime_type=None,
        metadata=artifact.meta if isinstance(artifact.meta, dict) else {},
    )
    row.kind = asset_kind(artifact.uri, artifact.artifact_type)
    return row
