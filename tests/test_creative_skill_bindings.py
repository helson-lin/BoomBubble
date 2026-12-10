"""Conversation Skill binding privacy and immutable snapshot helpers."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from boombuble.api import routes_jobs
from boombuble.api.auth import UserOut
from boombuble.schemas.creative_skills import CreativeSkillManifestV1


def _user(user_id: uuid.UUID) -> UserOut:
    return UserOut(id=str(user_id), username="skill-user", role="user")


def _resolved(*, owner_id: uuid.UUID, availability: str = "active"):
    now = datetime.now(UTC)
    manifest = CreativeSkillManifestV1.model_validate(
        {
            "name": "固定版本导演",
            "instructions": "保持真实材质。",
            "allowed_capabilities": ["canvas.graph.inspect"],
        }
    )
    return routes_jobs._ResolvedConversationSkill(
        binding=SimpleNamespace(bound_at=now, updated_at=now),
        skill=SimpleNamespace(id=uuid.uuid4(), owner_user_id=owner_id),
        version=SimpleNamespace(version=3, content_hash="hash-v3"),
        manifest=manifest,
        availability=availability,
        visible=True,
    )


def test_run_snapshot_is_exact_and_history_is_redacted_for_another_user():
    owner_id = uuid.uuid4()
    resolved = _resolved(owner_id=owner_id)
    snapshot = routes_jobs._skill_snapshot(resolved)
    run = SimpleNamespace(
        skill_snapshot=snapshot,
        created_by_user_id=owner_id,
    )

    owner_view = routes_jobs._skill_run_summary(run, user=_user(owner_id))
    outsider_view = routes_jobs._skill_run_summary(run, user=_user(uuid.uuid4()))

    assert snapshot["version"] == 3
    assert snapshot["content_hash"] == "hash-v3"
    assert snapshot["manifest"]["instructions"] == "保持真实材质。"
    assert owner_view is not None and owner_view.name == "固定版本导演"
    assert outsider_view is not None and outsider_view.private is True
    assert outsider_view.skill_id is None
    assert outsider_view.name is None


def test_authorized_skill_references_become_runtime_assets():
    owner_id = uuid.uuid4()
    resolved = _resolved(owner_id=owner_id)
    asset_id = uuid.uuid4()
    resolved = routes_jobs._ResolvedConversationSkill(
        **{
            **resolved.__dict__,
            "reference_assets": (
                SimpleNamespace(
                    id=asset_id,
                    uri="file:///style-reference.png",
                    name="风格参考",
                    mime_type="image/png",
                    kind="image",
                ),
            ),
        }
    )

    assert routes_jobs._skill_reference_turn_assets(resolved) == [
        {
            "asset_id": str(asset_id),
            "uri": "file:///style-reference.png",
            "name": "风格参考",
            "mime_type": "image/png",
            "kind": "image",
            "source": "skill_reference",
        }
    ]


async def test_corrupted_published_manifest_is_reported_as_invalid_configuration():
    owner_id = uuid.uuid4()
    now = datetime.now(UTC)
    row = (
        SimpleNamespace(
            bound_by_user_id=owner_id,
            bound_at=now,
            updated_at=now,
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            owner_user_id=owner_id,
            name="旧版本 Skill",
            status="active",
            deleted_at=None,
        ),
        SimpleNamespace(
            version=1,
            content_hash="bad-hash",
            manifest_json={"schema_version": 999},
        ),
    )
    result = MagicMock()
    result.one_or_none.return_value = row
    session = SimpleNamespace(execute=AsyncMock(return_value=result))

    resolved = await routes_jobs._resolve_conversation_skill(
        session,
        conversation_id=uuid.uuid4(),
        user=_user(owner_id),
    )
    summary = routes_jobs._skill_binding_summary(resolved)

    assert resolved is not None
    assert resolved.availability == "invalid_configuration"
    assert summary is not None
    assert summary.availability == "invalid_configuration"
    assert summary.name == "旧版本 Skill"


async def test_unavailable_binding_does_not_supersede_or_create_a_run(monkeypatch):
    project_id = uuid.uuid4()
    conversation = SimpleNamespace(id=uuid.uuid4(), project_id=project_id)
    job = SimpleNamespace(
        meta={"work_mode": "free"},
        project_id=project_id,
        trace_id=str(uuid.uuid4()),
        product_brief={},
    )
    session = SimpleNamespace(
        scalar=AsyncMock(return_value=conversation),
        rollback=AsyncMock(),
        commit=AsyncMock(),
        add=MagicMock(),
    )
    supersede = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(routes_jobs, "_project_conversation", AsyncMock(return_value=conversation))
    monkeypatch.setattr(routes_jobs, "_acquire_agent_run_slot", AsyncMock(return_value=True))
    monkeypatch.setattr(
        routes_jobs,
        "_resolve_conversation_skill",
        AsyncMock(return_value=_resolved(owner_id=uuid.uuid4(), availability="disabled")),
    )
    monkeypatch.setattr(routes_jobs, "_supersede_waiting_agent_runs", supersede)

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        routes_jobs.AgentMessageRequest(message="继续"),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(uuid.uuid4()),
    )
    frames = [frame async for frame in response.body_iterator]

    assert any('"code": "skill_binding_unavailable"' in frame for frame in frames)
    supersede.assert_not_awaited()
    session.add.assert_not_called()
    session.rollback.assert_awaited_once()
