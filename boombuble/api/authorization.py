"""Centralized project/resource authorization helpers."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.db.models import Artifact, Asset, Project, ProjectMember, VideoJob
from boombuble.media.uri_resolver import validate_public_https_url

READ_ROLES = {"owner", "admin", "editor", "operator", "viewer"}
WRITE_ROLES = {"owner", "admin", "editor", "operator"}


def _user_uuid(user: Any) -> uuid.UUID:
    try:
        return uuid.UUID(str(getattr(user, "id", user)))
    except (AttributeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="invalid authenticated user") from exc


async def get_project_access_role(
    session: AsyncSession,
    project: Project,
    user: Any,
) -> str:
    """Return the caller's effective role for an already-authorized project."""

    user_id = _user_uuid(user)
    if getattr(user, "role", None) == "admin":
        return "admin"
    if project.owner_user_id == user_id:
        return "owner"
    role = await session.scalar(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user_id,
            ProjectMember.status == "active",
            ProjectMember.role.in_(READ_ROLES),
        )
    )
    if role is None:
        raise HTTPException(status_code=404, detail="project not found")
    return str(role)


async def get_authorized_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    user: Any,
    *,
    write: bool = False,
    with_details: bool = True,
) -> VideoJob:
    """Load a job only when the user has access to its project.

    Returning 404 for both missing and unauthorized resources avoids turning
    resource IDs into an account/project enumeration oracle.
    """

    user_id = _user_uuid(user)
    stmt = (
        select(VideoJob)
        .join(VideoJob.project)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == VideoJob.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            VideoJob.id == job_id,
            or_(
                getattr(user, "role", None) == "admin",
                VideoJob.project.has(owner_user_id=user_id),
                ProjectMember.user_id.is_not(None),
            ),
        )
    ).options(selectinload(VideoJob.project))
    if with_details:
        stmt = stmt.options(
            selectinload(VideoJob.tasks),
            selectinload(VideoJob.artifacts),
        )
    job = (await session.execute(stmt)).unique().scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

    if write:
        if getattr(user, "role", None) == "admin":
            return job
        membership = await session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == job.project_id,
                ProjectMember.user_id == user_id,
                ProjectMember.status == "active",
            )
        )
        if job.project.owner_user_id != user_id and (
            membership is None or membership.role not in WRITE_ROLES
        ):
            raise HTTPException(status_code=404, detail="job not found")
    return job


async def ensure_project_access(
    session: AsyncSession,
    project_id: uuid.UUID,
    user: Any,
    *,
    write: bool = False,
) -> Any:
    """Authorize a project when the caller does not yet have a job ID."""

    from boombuble.db.models import Project

    user_id = _user_uuid(user)
    stmt = (
        select(Project)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Project.id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Project.id == project_id,
            or_(
                getattr(user, "role", None) == "admin",
                Project.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    project = (await session.execute(stmt)).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if write and getattr(user, "role", None) != "admin" and project.owner_user_id != user_id:
        membership = await session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
                ProjectMember.status == "active",
            )
        )
        if membership is None or membership.role not in WRITE_ROLES:
            raise HTTPException(status_code=404, detail="project not found")
    return project


async def ensure_uri_access(
    session: AsyncSession,
    uri: str,
    user: Any,
) -> None:
    """Require a URI to be represented by an authorized asset or artifact."""

    user_id = _user_uuid(user)
    asset_stmt = (
        select(Asset.id)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Asset.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Asset.uri == uri,
            Asset.deleted_at.is_(None),
            or_(
                getattr(user, "role", None) == "admin",
                Asset.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    if await session.scalar(asset_stmt) is not None:
        return

    artifact_stmt = (
        select(Artifact.id)
        .join(Artifact.job)
        .join(VideoJob.project)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == VideoJob.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Artifact.uri == uri,
            or_(
                getattr(user, "role", None) == "admin",
                Project.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    if await session.scalar(artifact_stmt) is None:
        raise HTTPException(status_code=404, detail="media not found")


async def ensure_uris_access(
    session: AsyncSession,
    uris: list[str],
    user: Any,
) -> None:
    """Authorize all non-public storage URIs in an input list.

    Private URIs are checked with two batched queries (assets + artifacts)
    instead of two round-trips per URI.
    """

    candidates: list[str] = []
    for uri in dict.fromkeys(str(item).strip() for item in uris if str(item).strip()):
        if uri.startswith(("http://", "https://")):
            try:
                validate_public_https_url(uri)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            continue
        candidates.append(uri)

    if not candidates:
        return

    user_id = _user_uuid(user)
    is_admin = getattr(user, "role", None) == "admin"

    asset_stmt = (
        select(Asset.uri)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Asset.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Asset.uri.in_(candidates),
            Asset.deleted_at.is_(None),
            or_(
                is_admin,
                Asset.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    authorized = set((await session.execute(asset_stmt)).scalars().all())
    missing = [uri for uri in candidates if uri not in authorized]
    if not missing:
        return

    artifact_stmt = (
        select(Artifact.uri)
        .join(Artifact.job)
        .join(VideoJob.project)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == VideoJob.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Artifact.uri.in_(missing),
            or_(
                is_admin,
                Project.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    authorized_artifacts = set((await session.execute(artifact_stmt)).scalars().all())
    if len(authorized_artifacts) < len(missing):
        raise HTTPException(status_code=404, detail="media not found")


async def authorized_assets_by_id(
    session: AsyncSession,
    asset_ids: list[uuid.UUID],
    user: Any,
    *,
    for_update: bool = False,
) -> dict[uuid.UUID, Asset]:
    """Resolve a bounded Asset-ID set without accepting client-provided URIs.

    The caller decides whether a missing row is a validation error or a 404.
    Returning only authorized rows keeps missing and unauthorized assets
    indistinguishable to API clients.
    """

    requested = list(dict.fromkeys(asset_ids))
    if not requested:
        return {}
    user_id = _user_uuid(user)
    stmt = (
        select(Asset)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Asset.project_id)
            & (ProjectMember.user_id == user_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            Asset.id.in_(requested),
            Asset.deleted_at.is_(None),
            or_(
                getattr(user, "role", None) == "admin",
                Asset.owner_user_id == user_id,
                ProjectMember.user_id.is_not(None),
            ),
        )
    )
    if for_update:
        stmt = stmt.with_for_update(of=Asset)
    rows = list((await session.execute(stmt)).unique().scalars().all())
    return {row.id: row for row in rows}


async def audit(
    session: AsyncSession,
    *,
    action: str,
    user: Any = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Append an audit event in the caller's transaction."""

    from boombuble.db.models import AuditLog

    user_id = _user_uuid(user) if user is not None else None
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            detail=detail or {},
            ip_address=ip_address,
            user_agent=user_agent,
        )
    )
