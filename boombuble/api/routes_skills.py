"""Private Creative Skill authoring, validation and publishing API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import audit, authorized_assets_by_id
from boombuble.api.deps import session_dep
from boombuble.creative_skills import (
    canonical_manifest_json,
    manifest_content_hash,
    validate_creative_skill,
)
from boombuble.db.models import CreativeSkill, CreativeSkillVersion
from boombuble.provider_config import refresh_provider_overrides
from boombuble.schemas.creative_skills import (
    CreativeSkillCreate,
    CreativeSkillDetail,
    CreativeSkillDraftPatch,
    CreativeSkillDuplicateRequest,
    CreativeSkillListResponse,
    CreativeSkillManifestV1,
    CreativeSkillPublishRequest,
    CreativeSkillSummary,
    CreativeSkillValidationResponse,
    CreativeSkillVersionOut,
)

router = APIRouter(prefix="/api/v1/skills", tags=["skills"])


def _skill_uuid(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Skill not found") from exc


def _user_uuid(user: UserOut) -> uuid.UUID:
    try:
        return uuid.UUID(user.id)
    except ValueError as exc:  # authenticated users always carry UUIDs
        raise HTTPException(status_code=401, detail="invalid authenticated user") from exc


async def _owned_skill(
    session: AsyncSession,
    raw_skill_id: str,
    user: UserOut,
    *,
    for_update: bool = False,
    with_versions: bool = True,
) -> CreativeSkill:
    statement = select(CreativeSkill).where(
        CreativeSkill.id == _skill_uuid(raw_skill_id),
        CreativeSkill.owner_user_id == _user_uuid(user),
        CreativeSkill.deleted_at.is_(None),
    )
    if with_versions:
        statement = statement.options(selectinload(CreativeSkill.versions))
    if for_update:
        statement = statement.with_for_update()
    skill = await session.scalar(statement)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


def _manifest(row: CreativeSkill) -> CreativeSkillManifestV1:
    return CreativeSkillManifestV1.model_validate(dict(row.draft_manifest_json or {}))


def _version_out(row: CreativeSkillVersion) -> CreativeSkillVersionOut:
    return CreativeSkillVersionOut(
        version=row.version,
        content_hash=row.content_hash,
        manifest=CreativeSkillManifestV1.model_validate(dict(row.manifest_json or {})),
        created_at=row.created_at,
    )


def _summary(row: CreativeSkill) -> CreativeSkillSummary:
    manifest = _manifest(row)
    return CreativeSkillSummary(
        id=row.id,
        name=row.name,
        description=row.description,
        status=row.status,
        visibility="private",
        current_version=row.current_version,
        draft_revision=row.draft_revision,
        cover_asset_id=row.cover_asset_id,
        reference_asset_count=len(manifest.reference_asset_ids),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _detail(
    row: CreativeSkill,
    *,
    versions: list[CreativeSkillVersion] | None = None,
) -> CreativeSkillDetail:
    version_rows = versions if versions is not None else list(row.versions or [])
    return CreativeSkillDetail(
        **_summary(row).model_dump(),
        draft_manifest=_manifest(row),
        versions=[_version_out(item) for item in version_rows],
    )


async def _authorized_ids(
    session: AsyncSession,
    manifest: CreativeSkillManifestV1,
    cover_asset_id: uuid.UUID | None,
    user: UserOut,
) -> set[uuid.UUID]:
    requested = list(manifest.reference_asset_ids)
    if cover_asset_id is not None:
        requested.append(cover_asset_id)
    return set((await authorized_assets_by_id(session, requested, user)).keys())


async def _validation(
    session: AsyncSession,
    manifest: CreativeSkillManifestV1,
    cover_asset_id: uuid.UUID | None,
    user: UserOut,
    *,
    require_cover: bool = True,
) -> CreativeSkillValidationResponse:
    await refresh_provider_overrides(session)
    return validate_creative_skill(
        manifest,
        authorized_asset_ids=await _authorized_ids(session, manifest, cover_asset_id, user),
        cover_asset_id=cover_asset_id,
        require_cover=require_cover,
    )


def _require_valid(result: CreativeSkillValidationResponse) -> None:
    if result.valid:
        return
    raise HTTPException(
        status_code=422,
        detail={
            "message": "Skill validation failed",
            "issues": [item.model_dump(mode="json") for item in result.issues],
        },
    )


def _require_revision(row: CreativeSkill, expected: int) -> None:
    if row.draft_revision != expected:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Skill draft has changed",
                "current_draft_revision": row.draft_revision,
            },
        )


@router.get("", response_model=CreativeSkillListResponse)
async def list_creative_skills(
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    q: Annotated[str, Query(max_length=120)] = "",
    skill_status: Annotated[
        Literal["draft", "active", "disabled"] | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CreativeSkillListResponse:
    """List only the current user's non-deleted private Skills."""

    filters = [
        CreativeSkill.owner_user_id == _user_uuid(user),
        CreativeSkill.deleted_at.is_(None),
    ]
    if skill_status:
        filters.append(CreativeSkill.status == skill_status)
    query = q.strip()
    if query:
        pattern = f"%{query}%"
        filters.append(
            or_(CreativeSkill.name.ilike(pattern), CreativeSkill.description.ilike(pattern))
        )
    total = int(await session.scalar(select(func.count(CreativeSkill.id)).where(*filters)) or 0)
    rows = list(
        (
            await session.scalars(
                select(CreativeSkill)
                .where(*filters)
                .order_by(CreativeSkill.updated_at.desc(), CreativeSkill.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    return CreativeSkillListResponse(skills=[_summary(row) for row in rows], total=total)


@router.post("", response_model=CreativeSkillDetail, status_code=201)
async def create_creative_skill(
    body: CreativeSkillCreate,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillDetail:
    """Create an editable private draft without creating a published version."""

    validation = await _validation(
        session,
        body.manifest,
        body.cover_asset_id,
        user,
        require_cover=False,
    )
    _require_valid(validation)
    row = CreativeSkill(
        owner_user_id=_user_uuid(user),
        name=body.manifest.name,
        description=body.manifest.description,
        cover_asset_id=body.cover_asset_id,
        status="draft",
        visibility="private",
        current_version=0,
        draft_revision=1,
        draft_manifest_json=canonical_manifest_json(body.manifest),
    )
    session.add(row)
    await session.flush()
    await audit(
        session,
        action="creative_skill.create",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={
            "draft_revision": 1,
            "reference_asset_count": len(body.manifest.reference_asset_ids),
        },
    )
    response = _detail(row, versions=[])
    await session.commit()
    return response


@router.get("/{skill_id}", response_model=CreativeSkillDetail)
async def get_creative_skill(
    skill_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillDetail:
    """Read one owned Skill, its current draft and immutable versions."""

    return _detail(await _owned_skill(session, skill_id, user))


@router.patch("/{skill_id}", response_model=CreativeSkillDetail)
async def update_creative_skill_draft(
    skill_id: str,
    body: CreativeSkillDraftPatch,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillDetail:
    """Replace only the editable draft using optimistic revision protection."""

    row = await _owned_skill(session, skill_id, user, for_update=True)
    _require_revision(row, body.expected_draft_revision)
    cover_asset_id = (
        body.cover_asset_id if "cover_asset_id" in body.model_fields_set else row.cover_asset_id
    )
    validation = await _validation(
        session,
        body.manifest,
        cover_asset_id,
        user,
        require_cover=False,
    )
    _require_valid(validation)
    row.name = body.manifest.name
    row.description = body.manifest.description
    row.cover_asset_id = cover_asset_id
    row.draft_manifest_json = canonical_manifest_json(body.manifest)
    row.draft_revision += 1
    row.updated_at = datetime.now(UTC)
    await audit(
        session,
        action="creative_skill.update_draft",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={
            "draft_revision": row.draft_revision,
            "reference_asset_count": len(body.manifest.reference_asset_ids),
        },
    )
    response = _detail(row)
    await session.commit()
    return response


@router.post("/{skill_id}/validate", response_model=CreativeSkillValidationResponse)
async def validate_creative_skill_draft(
    skill_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillValidationResponse:
    """Return a deterministic preview; never invoke an Agent or media provider."""

    row = await _owned_skill(session, skill_id, user, with_versions=False)
    result = await _validation(
        session,
        _manifest(row),
        row.cover_asset_id,
        user,
        require_cover=True,
    )
    await audit(
        session,
        action="creative_skill.validate",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={
            "valid": result.valid,
            "issue_codes": [item.code for item in result.issues],
        },
    )
    await session.commit()
    return result


@router.post("/{skill_id}/publish", response_model=CreativeSkillVersionOut)
async def publish_creative_skill(
    skill_id: str,
    body: CreativeSkillPublishRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillVersionOut:
    """Atomically publish the current draft as a new immutable version."""

    row = await _owned_skill(
        session,
        skill_id,
        user,
        for_update=True,
        with_versions=False,
    )
    _require_revision(row, body.expected_draft_revision)
    manifest = _manifest(row)
    _require_valid(
        await _validation(
            session,
            manifest,
            row.cover_asset_id,
            user,
            require_cover=True,
        )
    )
    next_version = row.current_version + 1
    version = CreativeSkillVersion(
        skill_id=row.id,
        version=next_version,
        manifest_json=canonical_manifest_json(manifest),
        content_hash=manifest_content_hash(manifest),
        created_by_user_id=_user_uuid(user),
    )
    session.add(version)
    row.current_version = next_version
    row.status = "active"
    # Publishing advances the optimistic revision even though the draft JSON
    # is unchanged. A duplicate request with the old revision then conflicts
    # deterministically after acquiring the row lock.
    row.draft_revision += 1
    row.updated_at = datetime.now(UTC)
    await session.flush()
    await audit(
        session,
        action="creative_skill.publish",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={
            "version": next_version,
            "content_hash": version.content_hash,
            "draft_revision": row.draft_revision,
        },
    )
    response = _version_out(version)
    await session.commit()
    return response


@router.post("/{skill_id}/duplicate", response_model=CreativeSkillDetail, status_code=201)
async def duplicate_creative_skill(
    skill_id: str,
    body: CreativeSkillDuplicateRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillDetail:
    """Copy one owned current draft into an independent private draft."""

    source = await _owned_skill(session, skill_id, user, with_versions=False)
    manifest = _manifest(source)
    copy_name = body.name or f"{manifest.name[:117].rstrip()} 副本"
    copied_manifest = CreativeSkillManifestV1.model_validate(
        {**manifest.model_dump(mode="json"), "name": copy_name}
    )
    validation = await _validation(
        session,
        copied_manifest,
        source.cover_asset_id,
        user,
        require_cover=False,
    )
    _require_valid(validation)
    duplicate = CreativeSkill(
        owner_user_id=_user_uuid(user),
        name=copied_manifest.name,
        description=copied_manifest.description,
        cover_asset_id=source.cover_asset_id,
        status="draft",
        visibility="private",
        current_version=0,
        draft_revision=1,
        draft_manifest_json=canonical_manifest_json(copied_manifest),
    )
    session.add(duplicate)
    await session.flush()
    await audit(
        session,
        action="creative_skill.duplicate",
        user=user,
        resource_type="creative_skill",
        resource_id=duplicate.id,
        detail={
            "source_skill_id": str(source.id),
            "reference_asset_count": len(copied_manifest.reference_asset_ids),
        },
    )
    response = _detail(duplicate, versions=[])
    await session.commit()
    return response


@router.post("/{skill_id}/disable", response_model=CreativeSkillSummary)
async def disable_creative_skill(
    skill_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillSummary:
    """Disable future use while retaining draft and published history."""

    row = await _owned_skill(session, skill_id, user, for_update=True)
    row.status = "disabled"
    row.updated_at = datetime.now(UTC)
    await audit(
        session,
        action="creative_skill.disable",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={"current_version": row.current_version},
    )
    response = _summary(row)
    await session.commit()
    return response


@router.delete("/{skill_id}", status_code=204, response_class=Response)
async def delete_creative_skill(
    skill_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> Response:
    """Soft-delete a private Skill without deleting published versions."""

    row = await _owned_skill(session, skill_id, user, for_update=True, with_versions=False)
    deleted_at = datetime.now(UTC)
    row.status = "deleted"
    row.deleted_at = deleted_at
    row.updated_at = deleted_at
    await audit(
        session,
        action="creative_skill.delete",
        user=user,
        resource_type="creative_skill",
        resource_id=row.id,
        detail={"current_version": row.current_version},
    )
    await session.commit()
    return Response(status_code=204)
