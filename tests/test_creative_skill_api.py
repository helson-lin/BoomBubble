"""Private Creative Skill API behavior without requiring a live database."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_skills
from boombuble.db.models import CreativeSkill, CreativeSkillVersion
from boombuble.schemas.creative_skills import (
    CreativeSkillCreate,
    CreativeSkillDraftPatch,
    CreativeSkillDuplicateRequest,
    CreativeSkillManifestV1,
    CreativeSkillPublishRequest,
    CreativeSkillValidationResponse,
)


def _user(user_id: uuid.UUID | None = None, *, role: str = "user"):
    return SimpleNamespace(id=str(user_id or uuid.uuid4()), role=role)


def _manifest(name: str = "品牌导演") -> CreativeSkillManifestV1:
    return CreativeSkillManifestV1.model_validate(
        {
            "name": name,
            "description": "私有创作方法",
            "instructions": "强调真实商品、克制运镜。",
            "allowed_capabilities": ["canvas.graph.inspect"],
            "cost_policy": {"max_media_tasks": 3, "confirmation_cny": 4},
        }
    )


def _validation(valid: bool = True) -> CreativeSkillValidationResponse:
    return CreativeSkillValidationResponse(
        valid=valid,
        issues=(
            []
            if valid
            else [
                {
                    "level": "error",
                    "code": "asset_unavailable",
                    "path": "reference_asset_ids",
                    "message": "素材不可用",
                }
            ]
        ),
        context_summary="CREATIVE_SKILL_UNTRUSTED_DATA",
        context_character_count=29,
        estimated_context_tokens=8,
        allowed_capabilities=["canvas.graph.inspect"],
        allowed_node_kinds=[],
        reference_asset_count=0,
        will_execute=False,
        media_tasks_created=0,
    )


class _WriteSession:
    def __init__(self, row: CreativeSkill | None = None) -> None:
        self.row = row
        self.added: list[object] = []
        self.commits = 0
        self.scalar_statements: list[object] = []

    def add(self, row: object) -> None:
        self.added.append(row)

    async def flush(self) -> None:
        now = datetime.now(UTC)
        for row in self.added:
            if isinstance(row, CreativeSkill):
                row.id = row.id or uuid.uuid4()
                row.created_at = row.created_at or now
                row.updated_at = row.updated_at or now
            elif isinstance(row, CreativeSkillVersion):
                row.created_at = row.created_at or now

    async def commit(self) -> None:
        self.commits += 1

    async def scalar(self, statement):
        self.scalar_statements.append(statement)
        return self.row


def _row(owner_id: uuid.UUID | None = None) -> CreativeSkill:
    now = datetime.now(UTC)
    row = CreativeSkill(
        id=uuid.uuid4(),
        owner_user_id=owner_id or uuid.uuid4(),
        name="品牌导演",
        description="私有创作方法",
        status="draft",
        visibility="private",
        current_version=0,
        draft_revision=1,
        draft_manifest_json=_manifest().model_dump(mode="json"),
        created_at=now,
        updated_at=now,
    )
    row.versions = []
    return row


async def test_create_only_creates_a_private_draft_and_safe_audit(monkeypatch):
    session = _WriteSession()
    user = _user()
    audit_call = AsyncMock()
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)
    monkeypatch.setattr(routes_skills, "audit", audit_call)

    result = await routes_skills.create_creative_skill(
        CreativeSkillCreate(manifest=_manifest()), session, user
    )

    skill = next(item for item in session.added if isinstance(item, CreativeSkill))
    assert result.status == "draft"
    assert result.current_version == 0
    assert result.versions == []
    assert skill.owner_user_id == uuid.UUID(user.id)
    assert skill.visibility == "private"
    assert validation.await_args.kwargs["require_cover"] is False
    detail = audit_call.await_args.kwargs["detail"]
    assert "instructions" not in detail
    assert "manifest" not in detail


async def test_owned_lookup_returns_404_for_missing_or_other_user():
    session = _WriteSession(row=None)
    user = _user(role="admin")

    with pytest.raises(HTTPException) as caught:
        await routes_skills._owned_skill(session, str(uuid.uuid4()), user, with_versions=False)

    assert caught.value.status_code == 404
    statement = session.scalar_statements[0]
    assert "creative_skills.owner_user_id" in str(statement)
    assert uuid.UUID(user.id) in statement.compile().params.values()


async def test_list_is_owner_scoped_even_for_admin():
    user = _user(role="admin")
    session = SimpleNamespace(
        scalar=AsyncMock(return_value=0),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])),
    )

    result = await routes_skills.list_creative_skills(session, user)

    assert result.total == 0
    statement = session.scalars.await_args.args[0]
    assert "creative_skills.owner_user_id" in str(statement)
    assert uuid.UUID(user.id) in statement.compile().params.values()


async def test_publish_is_monotonic_and_keeps_previous_version_json(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    session = _WriteSession(row=row)
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)
    monkeypatch.setattr(routes_skills, "audit", AsyncMock())

    first = await routes_skills.publish_creative_skill(
        str(row.id),
        CreativeSkillPublishRequest(expected_draft_revision=1),
        session,
        _user(owner_id),
    )
    first_row = next(
        item
        for item in session.added
        if isinstance(item, CreativeSkillVersion) and item.version == 1
    )
    first_json = dict(first_row.manifest_json)
    row.draft_manifest_json = _manifest("修改后的草稿").model_dump(mode="json")
    row.draft_revision = 3
    second = await routes_skills.publish_creative_skill(
        str(row.id),
        CreativeSkillPublishRequest(expected_draft_revision=3),
        session,
        _user(owner_id),
    )

    assert first.version == 1
    assert second.version == 2
    assert row.draft_revision == 4
    assert row.current_version == 2
    assert row.status == "active"
    assert first_row.manifest_json == first_json
    assert first_row.manifest_json["name"] == "品牌导演"
    assert second.manifest.name == "修改后的草稿"
    assert all(
        call.kwargs["require_cover"] is True
        for call in validation.await_args_list
    )


async def test_stale_draft_revision_fails_before_publish(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    row.draft_revision = 3
    session = _WriteSession(row=row)
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)

    with pytest.raises(HTTPException) as caught:
        await routes_skills.publish_creative_skill(
            str(row.id),
            CreativeSkillPublishRequest(expected_draft_revision=2),
            session,
            _user(owner_id),
        )

    assert caught.value.status_code == 409
    validation.assert_not_awaited()
    assert not any(isinstance(item, CreativeSkillVersion) for item in session.added)


async def test_patch_preserves_cover_when_field_is_omitted(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    row.cover_asset_id = uuid.uuid4()
    session = _WriteSession(row=row)
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)
    monkeypatch.setattr(routes_skills, "audit", AsyncMock())

    await routes_skills.update_creative_skill_draft(
        str(row.id),
        CreativeSkillDraftPatch(
            expected_draft_revision=1,
            manifest=_manifest("改名后仍保留封面"),
        ),
        session,
        _user(owner_id),
    )

    assert row.cover_asset_id is not None
    assert validation.await_args.args[2] == row.cover_asset_id
    assert validation.await_args.kwargs["require_cover"] is False


async def test_patch_allows_saving_a_draft_without_a_cover(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    session = _WriteSession(row=row)
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)
    monkeypatch.setattr(routes_skills, "audit", AsyncMock())

    result = await routes_skills.update_creative_skill_draft(
        str(row.id),
        CreativeSkillDraftPatch(
            expected_draft_revision=1,
            manifest=_manifest("无封面草稿"),
            cover_asset_id=None,
        ),
        session,
        _user(owner_id),
    )

    assert result.name == "无封面草稿"
    assert result.cover_asset_id is None
    assert validation.await_args.kwargs["require_cover"] is False


async def test_duplicate_rechecks_assets_and_does_not_silently_drop_them(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    session = _WriteSession(row=row)
    monkeypatch.setattr(routes_skills, "_validation", AsyncMock(return_value=_validation(False)))

    with pytest.raises(HTTPException) as caught:
        await routes_skills.duplicate_creative_skill(
            str(row.id), CreativeSkillDuplicateRequest(), session, _user(owner_id)
        )

    assert caught.value.status_code == 422
    assert not any(isinstance(item, CreativeSkill) for item in session.added)


async def test_duplicate_default_name_remains_within_manifest_limit(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    row.name = "长" * 120
    row.draft_manifest_json = _manifest("长" * 120).model_dump(mode="json")
    session = _WriteSession(row=row)
    monkeypatch.setattr(routes_skills, "_validation", AsyncMock(return_value=_validation()))
    monkeypatch.setattr(routes_skills, "audit", AsyncMock())

    result = await routes_skills.duplicate_creative_skill(
        str(row.id), CreativeSkillDuplicateRequest(), session, _user(owner_id)
    )

    assert result.name.endswith("副本")
    assert len(result.name) == 120


async def test_validate_preview_never_claims_execution(monkeypatch):
    owner_id = uuid.uuid4()
    row = _row(owner_id)
    session = _WriteSession(row=row)
    validation = AsyncMock(return_value=_validation())
    monkeypatch.setattr(routes_skills, "_validation", validation)
    monkeypatch.setattr(routes_skills, "audit", AsyncMock())

    result = await routes_skills.validate_creative_skill_draft(
        str(row.id), session, _user(owner_id)
    )

    assert result.will_execute is False
    assert result.media_tasks_created == 0
    assert validation.await_args.kwargs["require_cover"] is True
    assert not any(
        item.__class__.__name__ in {"AgentRun", "JobTask", "OutboxEvent"} for item in session.added
    )
