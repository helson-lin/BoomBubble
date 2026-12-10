"""Opt-in PostgreSQL verification for private Creative Skill invariants."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from boombuble.api import routes_skills
from boombuble.api.auth import UserOut
from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import (
    Asset,
    AuditLog,
    CreativeSkill,
    CreativeSkillVersion,
    User,
)
from boombuble.schemas.creative_skills import (
    CreativeSkillCreate,
    CreativeSkillDraftPatch,
    CreativeSkillDuplicateRequest,
    CreativeSkillPublishRequest,
)
from boombuble.security import hash_password

pytestmark = pytest.mark.asyncio


def _manifest(name: str, asset_id: uuid.UUID, instructions: str) -> dict:
    return {
        "name": name,
        "description": "真实 PostgreSQL 验收",
        "instructions": instructions,
        "allowed_capabilities": ["canvas.graph.inspect"],
        "reference_asset_ids": [str(asset_id)],
        "cost_policy": {"max_media_tasks": 3, "confirmation_cny": 4},
    }


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL Creative Skill test",
)
async def test_real_private_versions_concurrent_publish_and_soft_delete():
    suffix = uuid.uuid4().hex[:12]
    factory = get_session_factory()
    owner_id: uuid.UUID | None = None
    outsider_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    skill_id: uuid.UUID | None = None

    async with factory() as db:
        owner = User(
            username=f"skill-owner-{suffix}",
            password_hash=hash_password("skill-owner-password"),
            role="user",
            is_active=True,
        )
        outsider = User(
            username=f"skill-outsider-{suffix}",
            password_hash=hash_password("skill-outsider-password"),
            role="user",
            is_active=True,
        )
        db.add_all([owner, outsider])
        await db.flush()
        owner_id = owner.id
        outsider_id = outsider.id
        asset = Asset(
            owner_user_id=owner.id,
            source="upload",
            kind="image",
            name="skill reference",
            uri=f"skill-test://{suffix}/reference.png",
            storage_backend="local",
        )
        db.add(asset)
        await db.flush()
        asset_id = asset.id
        owner_out = UserOut(id=str(owner.id), username=owner.username, role=owner.role)
        created = await routes_skills.create_creative_skill(
            CreativeSkillCreate.model_validate(
                {
                    "manifest": _manifest(
                        f"skill-{suffix}", asset.id, "第一版不可变创作说明"
                    ),
                    "cover_asset_id": str(asset.id),
                }
            ),
            db,
            owner_out,
        )
        skill_id = created.id

    assert owner_id and outsider_id and asset_id and skill_id
    owner_out = UserOut(id=str(owner_id), username=f"skill-owner-{suffix}", role="user")
    outsider_out = UserOut(id=str(outsider_id), username=f"skill-outsider-{suffix}", role="user")

    async with factory() as outsider_db:
        with pytest.raises(HTTPException) as unauthorized:
            await routes_skills.get_creative_skill(str(skill_id), outsider_db, outsider_out)
        assert unauthorized.value.status_code == 404

    async def publish_once():
        async with factory() as publish_db:
            return await routes_skills.publish_creative_skill(
                str(skill_id),
                CreativeSkillPublishRequest(expected_draft_revision=1),
                publish_db,
                owner_out,
            )

    concurrent = await asyncio.gather(publish_once(), publish_once(), return_exceptions=True)
    successes = [item for item in concurrent if not isinstance(item, BaseException)]
    conflicts = [
        item for item in concurrent if isinstance(item, HTTPException) and item.status_code == 409
    ]
    assert len(successes) == 1
    assert len(conflicts) == 1

    async with factory() as db:
        skill = await db.get(CreativeSkill, skill_id)
        assert skill is not None
        assert skill.current_version == 1
        assert skill.draft_revision == 2
        version_one = await db.get(CreativeSkillVersion, (skill_id, 1))
        assert version_one is not None
        version_one_json = dict(version_one.manifest_json)

        updated = await routes_skills.update_creative_skill_draft(
            str(skill_id),
            CreativeSkillDraftPatch.model_validate(
                {
                    "expected_draft_revision": 2,
                    "manifest": _manifest(
                        f"skill-{suffix}", asset_id, "第二版不同的创作说明"
                    ),
                    "cover_asset_id": str(asset_id),
                }
            ),
            db,
            owner_out,
        )
        assert updated.draft_revision == 3
        second = await routes_skills.publish_creative_skill(
            str(skill_id),
            CreativeSkillPublishRequest(expected_draft_revision=3),
            db,
            owner_out,
        )
        assert second.version == 2

    async with factory() as db:
        version_one = await db.get(CreativeSkillVersion, (skill_id, 1))
        assert version_one is not None
        assert version_one.manifest_json == version_one_json
        assert version_one.manifest_json["instructions"] == "第一版不可变创作说明"

        asset = await db.get(Asset, asset_id)
        assert asset is not None
        asset.deleted_at = datetime.now(UTC)
        await db.commit()

    async with factory() as db:
        validation = await routes_skills.validate_creative_skill_draft(str(skill_id), db, owner_out)
        assert validation.valid is False
        assert {item.code for item in validation.issues} == {"asset_unavailable"}
        with pytest.raises(HTTPException) as publish_error:
            await routes_skills.publish_creative_skill(
                str(skill_id),
                CreativeSkillPublishRequest(expected_draft_revision=4),
                db,
                owner_out,
            )
        assert publish_error.value.status_code == 422
        with pytest.raises(HTTPException) as duplicate_error:
            await routes_skills.duplicate_creative_skill(
                str(skill_id), CreativeSkillDuplicateRequest(), db, owner_out
            )
        assert duplicate_error.value.status_code == 422

    async with factory() as db:
        await routes_skills.delete_creative_skill(str(skill_id), db, owner_out)

    async with factory() as db:
        skill = await db.get(CreativeSkill, skill_id)
        assert skill is not None and skill.status == "deleted"
        assert skill.deleted_at is not None
        version_count = await db.scalar(
            select(func.count(CreativeSkillVersion.version)).where(
                CreativeSkillVersion.skill_id == skill_id
            )
        )
        assert version_count == 2

    async with factory() as db:
        await db.execute(
            delete(AuditLog).where(
                AuditLog.resource_type == "creative_skill",
                AuditLog.resource_id == skill_id,
            )
        )
        await db.execute(delete(CreativeSkill).where(CreativeSkill.id == skill_id))
        await db.execute(delete(Asset).where(Asset.id == asset_id))
        await db.execute(delete(User).where(User.id.in_([owner_id, outsider_id])))
        await db.commit()
    await get_engine().dispose()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
