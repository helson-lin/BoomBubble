"""Static contract checks for the private Creative Skill migration."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.db.models import CreativeSkill, CreativeSkillVersion

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic" / "versions" / "016_private_creative_skills.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load():
    spec = importlib.util.spec_from_file_location("creative_skills_016", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_creates_private_drafts_and_immutable_versions(monkeypatch):
    migration = _load()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    tables = [call for call in recorder.calls if call[0] == "create_table"]
    assert [call[1][0] for call in tables] == [
        "creative_skills",
        "creative_skill_versions",
    ]
    skill_columns = {item.name: item for item in tables[0][1][1:] if isinstance(item, sa.Column)}
    assert {
        "id",
        "owner_user_id",
        "name",
        "description",
        "cover_asset_id",
        "status",
        "visibility",
        "current_version",
        "draft_revision",
        "draft_manifest_json",
        "created_at",
        "updated_at",
        "deleted_at",
    } == set(skill_columns)
    assert skill_columns["owner_user_id"].nullable is False
    assert skill_columns["draft_manifest_json"].nullable is False

    version_columns = {item.name: item for item in tables[1][1][1:] if isinstance(item, sa.Column)}
    assert {
        "skill_id",
        "version",
        "manifest_json",
        "content_hash",
        "created_by_user_id",
        "created_at",
    } == set(version_columns)
    primary_key = next(
        item for item in tables[1][1][1:] if isinstance(item, sa.PrimaryKeyConstraint)
    )
    assert list(primary_key._pending_colargs) == ["skill_id", "version"]


def test_model_matches_migration_contract_and_versions_have_no_updated_at():
    skill = CreativeSkill.__table__
    version = CreativeSkillVersion.__table__

    assert {
        "owner_user_id",
        "status",
        "visibility",
        "current_version",
        "draft_revision",
        "draft_manifest_json",
        "deleted_at",
    }.issubset(skill.c.keys())
    assert tuple(column.name for column in version.primary_key.columns) == (
        "skill_id",
        "version",
    )
    assert "updated_at" not in version.c


def test_downgrade_drops_versions_before_skills(monkeypatch):
    migration = _load()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    dropped_tables = [call[1][0] for call in recorder.calls if call[0] == "drop_table"]
    assert dropped_tables == ["creative_skill_versions", "creative_skills"]
