"""Contract tests for migration 018 project-scoped canvas task fences."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.db.models import CanvasTaskFence

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_PATH = ROOT / "alembic" / "versions" / "018_canvas_task_fences.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load_migration():
    spec = importlib.util.spec_from_file_location("canvas_task_fences_018", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_creates_project_node_fence_with_task_and_job_cascades(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    create = next(call for call in recorder.calls if call[0] == "create_table")
    assert create[1][0] == "canvas_task_fences"
    items = create[1][1:]
    columns = {item.name: item for item in items if isinstance(item, sa.Column)}
    assert set(columns) == {"project_id", "node_id", "task_id", "job_id", "created_at"}
    primary = next(item for item in items if isinstance(item, sa.PrimaryKeyConstraint))
    assert primary._pending_colargs == ["project_id", "node_id"]
    unique = next(item for item in items if isinstance(item, sa.UniqueConstraint))
    assert unique.name == "uq_canvas_task_fences_task_id"
    assert unique._pending_colargs == ["task_id"]
    foreign_keys = [item for item in items if isinstance(item, sa.ForeignKeyConstraint)]
    assert {
        tuple(constraint._pending_colargs): constraint.ondelete for constraint in foreign_keys
    } == {
        ("project_id",): "CASCADE",
        ("task_id",): "CASCADE",
        ("job_id",): "CASCADE",
    }
    assert (
        "create_index",
        ("ix_canvas_task_fences_job_id", "canvas_task_fences", ["job_id"]),
        {},
    ) in recorder.calls


def test_downgrade_drops_index_before_fence_table(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    assert recorder.calls == [
        (
            "drop_index",
            ("ix_canvas_task_fences_job_id",),
            {"table_name": "canvas_task_fences"},
        ),
        ("drop_table", ("canvas_task_fences",), {}),
    ]


def test_fence_model_is_project_scoped_and_one_per_task():
    table = CanvasTaskFence.__table__
    assert tuple(column.name for column in table.primary_key.columns) == (
        "project_id",
        "node_id",
    )
    unique_columns = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, sa.UniqueConstraint)
    }
    assert ("task_id",) in unique_columns
