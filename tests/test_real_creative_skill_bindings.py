"""Opt-in PostgreSQL verification for fixed-version Skill bindings and snapshots."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from boombuble.api import routes_jobs, routes_skills
from boombuble.api.auth import UserOut
from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import (
    AgentRun,
    Asset,
    AuditLog,
    Conversation,
    ConversationSkillBinding,
    CreativeSkill,
    CreativeSkillVersion,
    Project,
    ProjectMember,
    User,
    VideoJob,
)
from boombuble.schemas.api import AgentMessageRequest
from boombuble.schemas.creative_skills import (
    CreativeSkillBindRequest,
    CreativeSkillCreate,
    CreativeSkillDraftPatch,
    CreativeSkillPublishRequest,
)
from boombuble.security import hash_password

pytestmark = pytest.mark.asyncio


def _manifest(name: str, asset_id: uuid.UUID, instructions: str) -> dict:
    return {
        "name": name,
        "instructions": instructions,
        "allowed_capabilities": ["canvas.graph.inspect"],
        "reference_asset_ids": [str(asset_id)],
        "cost_policy": {"max_media_tasks": 1, "confirmation_cny": 0},
    }


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL Creative Skill binding test",
)
async def test_real_fixed_binding_turn_snapshot_privacy_and_invalid_state():
    suffix = uuid.uuid4().hex[:12]
    factory = get_session_factory()
    owner_id: uuid.UUID | None = None
    outsider_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    skill_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None

    async with factory() as db:
        owner = User(
            username=f"binding-owner-{suffix}",
            password_hash=hash_password("binding-owner-password"),
            role="user",
            is_active=True,
        )
        outsider = User(
            username=f"binding-outsider-{suffix}",
            password_hash=hash_password("binding-outsider-password"),
            role="user",
            is_active=True,
        )
        db.add_all([owner, outsider])
        await db.flush()
        owner_id, outsider_id = owner.id, outsider.id
        project = Project(owner_user_id=owner.id, name=f"binding-{suffix}")
        db.add(project)
        await db.flush()
        project_id = project.id
        db.add_all(
            [
                ProjectMember(
                    project_id=project.id,
                    user_id=owner.id,
                    role="owner",
                    status="active",
                ),
                ProjectMember(
                    project_id=project.id,
                    user_id=outsider.id,
                    role="editor",
                    status="active",
                ),
            ]
        )
        job = VideoJob(
            project_id=project.id,
            product_id=f"binding-{suffix}",
            platform="general",
            style="general",
            duration_sec=20,
            variant_count=1,
            status="READY",
            current_version=1,
            product_brief={},
            meta={"work_mode": "free"},
        )
        conversation = Conversation(project_id=project.id)
        asset = Asset(
            owner_user_id=owner.id,
            project_id=project.id,
            source="upload",
            kind="image",
            name="binding reference",
            uri=f"binding-test://{suffix}/reference.png",
            storage_backend="local",
        )
        db.add_all([job, conversation, asset])
        await db.flush()
        job_id, conversation_id, asset_id = job.id, conversation.id, asset.id
        owner_out = UserOut(id=str(owner.id), username=owner.username, role="user")
        skill = await routes_skills.create_creative_skill(
            CreativeSkillCreate.model_validate(
                {
                    "manifest": _manifest(f"skill-{suffix}", asset.id, "版本一规则"),
                    "cover_asset_id": str(asset.id),
                }
            ),
            db,
            owner_out,
        )
        skill_id = skill.id
        await routes_skills.publish_creative_skill(
            str(skill.id),
            CreativeSkillPublishRequest(expected_draft_revision=1),
            db,
            owner_out,
        )

    assert all(
        item is not None
        for item in (
            owner_id,
            outsider_id,
            project_id,
            job_id,
            conversation_id,
            skill_id,
            asset_id,
        )
    )
    owner_out = UserOut(id=str(owner_id), username=f"binding-owner-{suffix}", role="user")
    outsider_out = UserOut(id=str(outsider_id), username=f"binding-outsider-{suffix}", role="user")

    async with factory() as db:
        bound = await routes_jobs.bind_agent_session_skill(
            str(job_id),
            str(conversation_id),
            CreativeSkillBindRequest(skill_id=skill_id),
            db,
            owner_out,
        )
        assert bound.binding is not None and bound.binding.version == 1

    async with factory() as db:
        with pytest.raises(HTTPException) as private_error:
            await routes_jobs.bind_agent_session_skill(
                str(job_id),
                str(conversation_id),
                CreativeSkillBindRequest(skill_id=skill_id),
                db,
                outsider_out,
            )
        assert private_error.value.status_code == 404
        await db.rollback()

    async with factory() as db:
        updated = await routes_skills.update_creative_skill_draft(
            str(skill_id),
            CreativeSkillDraftPatch.model_validate(
                {
                    "expected_draft_revision": 2,
                    "manifest": _manifest(
                        f"skill-{suffix}", asset_id, "版本二规则不得影响已绑定会话"
                    ),
                }
            ),
            db,
            owner_out,
        )
        assert updated.draft_revision == 3
        await routes_skills.publish_creative_skill(
            str(skill_id),
            CreativeSkillPublishRequest(expected_draft_revision=3),
            db,
            owner_out,
        )

    async with factory() as db:
        concurrent_conversation = Conversation(project_id=project_id)
        db.add(concurrent_conversation)
        await db.flush()
        concurrent_conversation_id = concurrent_conversation.id
        await db.commit()

    async with factory() as db:
        updated = await routes_skills.update_creative_skill_draft(
            str(skill_id),
            CreativeSkillDraftPatch.model_validate(
                {
                    "expected_draft_revision": 4,
                    "manifest": _manifest(f"skill-{suffix}", asset_id, "版本三并发发布规则"),
                }
            ),
            db,
            owner_out,
        )
        assert updated.draft_revision == 5

    async def concurrent_bind():
        async with factory() as db:
            return await routes_jobs.bind_agent_session_skill(
                str(job_id),
                str(concurrent_conversation_id),
                CreativeSkillBindRequest(skill_id=skill_id),
                db,
                owner_out,
            )

    async def concurrent_publish():
        async with factory() as db:
            return await routes_skills.publish_creative_skill(
                str(skill_id),
                CreativeSkillPublishRequest(expected_draft_revision=5),
                db,
                owner_out,
            )

    concurrent_results = await asyncio.gather(
        concurrent_bind(), concurrent_publish(), return_exceptions=True
    )
    assert not any(isinstance(item, BaseException) for item in concurrent_results)
    async with factory() as db:
        concurrent_binding = await db.get(ConversationSkillBinding, concurrent_conversation_id)
        assert concurrent_binding is not None
        assert concurrent_binding.skill_version in {2, 3}
        assert (
            await db.get(
                CreativeSkillVersion,
                (skill_id, concurrent_binding.skill_version),
            )
            is not None
        )

    async with factory() as db:
        detail = await routes_jobs.get_agent_session(
            str(job_id), str(conversation_id), db, owner_out
        )
        assert detail.active_skill is not None
        assert detail.active_skill.version == 1

        response = await routes_jobs.stream_agent_message(
            str(job_id),
            AgentMessageRequest(
                message="冻结版本一快照",
                session_id=str(conversation_id),
                execution_mode="analyze",
            ),
            SimpleNamespace(base_url="http://testserver/"),
            db,
            owner_out,
        )
        first_frame = await response.body_iterator.__anext__()
        assert '"type": "session"' in first_frame
        await response.body_iterator.aclose()
        await routes_jobs.release_agent_run(str(job_id), db, owner_out)

    async with factory() as db:
        run = await db.scalar(
            select(AgentRun)
            .where(AgentRun.conversation_id == conversation_id)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        )
        assert run is not None
        assert run.skill_id == skill_id
        assert run.skill_version == 1
        assert run.skill_snapshot["version"] == 1
        assert run.skill_snapshot["manifest"]["instructions"] == "版本一规则"
        first_run_id = run.id

        outsider_detail = await routes_jobs.get_agent_session(
            str(job_id), str(conversation_id), db, outsider_out
        )
        assert outsider_detail.active_skill is not None
        assert outsider_detail.active_skill.availability == "private"
        assert outsider_detail.active_skill.skill_id is None
        assert outsider_detail.runs[-1].skill is not None
        assert outsider_detail.runs[-1].skill.private is True

    async with factory() as db:
        asset = await db.get(Asset, asset_id)
        assert asset is not None
        asset.deleted_at = datetime.now(UTC)
        await db.commit()

    async with factory() as db:
        run_count_before = await db.scalar(
            select(func.count(AgentRun.id)).where(AgentRun.conversation_id == conversation_id)
        )
        response = await routes_jobs.stream_agent_message(
            str(job_id),
            AgentMessageRequest(message="失效素材不能启动", session_id=str(conversation_id)),
            SimpleNamespace(base_url="http://testserver/"),
            db,
            owner_out,
        )
        frames = [frame async for frame in response.body_iterator]
        assert any('"availability": "invalid_assets"' in frame for frame in frames)
        run_count_after = await db.scalar(
            select(func.count(AgentRun.id)).where(AgentRun.conversation_id == conversation_id)
        )
        assert run_count_after == run_count_before
        asset = await db.get(Asset, asset_id)
        assert asset is not None
        asset.deleted_at = None
        await db.commit()

    async with factory() as db:
        await routes_skills.disable_creative_skill(str(skill_id), db, owner_out)

    async with factory() as db:
        run_count_before = await db.scalar(
            select(func.count(AgentRun.id)).where(AgentRun.conversation_id == conversation_id)
        )
        response = await routes_jobs.stream_agent_message(
            str(job_id),
            AgentMessageRequest(message="不应创建新轮次", session_id=str(conversation_id)),
            SimpleNamespace(base_url="http://testserver/"),
            db,
            owner_out,
        )
        frames = [frame async for frame in response.body_iterator]
        assert any('"availability": "disabled"' in frame for frame in frames)
        run_count_after = await db.scalar(
            select(func.count(AgentRun.id)).where(AgentRun.conversation_id == conversation_id)
        )
        assert run_count_after == run_count_before

        await routes_jobs.unbind_agent_session_skill(
            str(job_id), str(conversation_id), db, owner_out
        )
        assert await db.get(ConversationSkillBinding, conversation_id) is None
        preserved = await db.get(AgentRun, first_run_id)
        assert preserved is not None
        assert preserved.skill_snapshot["manifest"]["instructions"] == "版本一规则"

    async with factory() as db:
        await db.execute(delete(AuditLog).where(AuditLog.user_id.in_([owner_id, outsider_id])))
        await db.execute(delete(Project).where(Project.id == project_id))
        await db.execute(delete(CreativeSkill).where(CreativeSkill.id == skill_id))
        await db.execute(delete(Asset).where(Asset.id == asset_id))
        await db.execute(delete(User).where(User.id.in_([owner_id, outsider_id])))
        await db.commit()
    await get_engine().dispose()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
