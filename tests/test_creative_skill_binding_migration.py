"""Static contract checks for fixed-version Skill bindings and run snapshots."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.db.models import AgentRun, ConversationSkillBinding

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic" / "versions" / "017_conversation_skill_bindings.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load():
    spec = importlib.util.spec_from_file_location("creative_skill_bindings_017", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_creates_one_fixed_version_binding_and_run_snapshot(monkeypatch):
    migration = _load()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    table = next(call for call in recorder.calls if call[0] == "create_table")
    assert table[1][0] == "conversation_skill_bindings"
    columns = {item.name: item for item in table[1][1:] if isinstance(item, sa.Column)}
    assert set(columns) == {
        "conversation_id",
        "skill_id",
        "skill_version",
        "bound_by_user_id",
        "bound_at",
        "updated_at",
    }
    primary_key = next(item for item in table[1][1:] if isinstance(item, sa.PrimaryKeyConstraint))
    assert list(primary_key._pending_colargs) == ["conversation_id"]
    composite_fk = next(
        item
        for item in table[1][1:]
        if isinstance(item, sa.ForeignKeyConstraint) and len(item.column_keys) == 2
    )
    assert composite_fk.column_keys == ["skill_id", "skill_version"]

    added_columns = [call[1][1].name for call in recorder.calls if call[0] == "add_column"]
    assert added_columns == ["skill_id", "skill_version", "skill_snapshot"]


def test_models_expose_binding_primary_key_and_snapshot_fields():
    binding = ConversationSkillBinding.__table__
    run = AgentRun.__table__

    assert tuple(column.name for column in binding.primary_key.columns) == ("conversation_id",)
    assert {"skill_id", "skill_version", "bound_by_user_id"}.issubset(binding.c.keys())
    assert {"skill_id", "skill_version", "skill_snapshot"}.issubset(run.c.keys())
    assert run.c.skill_snapshot.nullable is False


def test_downgrade_removes_run_snapshot_before_binding_table(monkeypatch):
    migration = _load()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    dropped_columns = [call[1][1] for call in recorder.calls if call[0] == "drop_column"]
    assert dropped_columns == ["skill_snapshot", "skill_version", "skill_id"]
    dropped_tables = [call[1][0] for call in recorder.calls if call[0] == "drop_table"]
    assert dropped_tables == ["conversation_skill_bindings"]
