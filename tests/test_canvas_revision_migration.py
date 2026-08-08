"""Contract tests for migration 007 canvas revision backfill."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_PATH = ROOT / "alembic" / "versions" / "007_canvas_revisions.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load_migration():
    spec = importlib.util.spec_from_file_location("canvas_revision_migration_007", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalized_sql(statement: sa.sql.elements.TextClause) -> str:
    return " ".join(str(statement).split()).lower()


def test_upgrade_adds_revision_audit_columns_and_deterministic_backfill(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    add_columns = [call for call in recorder.calls if call[0] == "add_column"]
    assert [call[1][1].name for call in add_columns] == ["reason", "created_by_user_id"]

    reason = add_columns[0][1][1]
    assert isinstance(reason.type, sa.Text)
    assert reason.nullable is False
    assert str(reason.server_default.arg) == "edit"

    created_by = add_columns[1][1][1]
    assert created_by.nullable is True

    foreign_keys = [call for call in recorder.calls if call[0] == "create_foreign_key"]
    assert foreign_keys == [
        (
            "create_foreign_key",
            (
                "fk_canvas_graphs_created_by_user_id_users",
                "canvas_graphs",
                "users",
                ["created_by_user_id"],
                ["id"],
            ),
            {"ondelete": "SET NULL"},
        )
    ]

    statements = [
        _normalized_sql(call[1][0]) for call in recorder.calls if call[0] == "execute"
    ]
    assert len(statements) == 3
    graph_sql, node_sql, edge_sql = statements

    # One latest free/agent job is selected per project. Existing normalized
    # projects are explicitly skipped rather than overwritten.
    assert "partition by j.project_id" in graph_sql
    assert "order by j.updated_at desc, j.created_at desc, j.id desc" in graph_sql
    assert "where candidate_rank = 1" in graph_sql
    assert "in ('free', 'agent')" in graph_sql
    assert "where not exists" in graph_sql
    assert "existing.project_id = h.project_id" in graph_sql
    assert "'backfill'" in graph_sql
    assert "h.owner_user_id" in graph_sql

    # Stable graph/child identifiers make the selected legacy head repeatable,
    # while ordinality preserves duplicate client IDs without PK collisions.
    assert "boombuble-canvas-graph:" in graph_sql
    assert "boombuble-canvas-node:" in node_sql
    assert "with ordinality" in node_sql
    assert "boombuble-canvas-edge:" in edge_sql
    assert "with ordinality" in edge_sql

    # Migration 007 only reads video_jobs.metadata. The source of truth used
    # for downgrade/re-upgrade fallback is never changed or deleted.
    all_sql = " ".join(statements)
    assert "update video_jobs" not in all_sql
    assert "delete from video_jobs" not in all_sql


def test_downgrade_removes_only_backfill_rows_and_new_columns(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    assert recorder.calls[0][0] == "execute"
    assert _normalized_sql(recorder.calls[0][1][0]) == (
        "delete from canvas_graphs where reason = 'backfill'"
    )
    assert recorder.calls[1] == (
        "drop_constraint",
        ("fk_canvas_graphs_created_by_user_id_users", "canvas_graphs"),
        {"type_": "foreignkey"},
    )
    assert recorder.calls[2][0:2] == (
        "drop_column",
        ("canvas_graphs", "created_by_user_id"),
    )
    assert recorder.calls[3][0:2] == (
        "drop_column",
        ("canvas_graphs", "reason"),
    )

    downgrade_sql = " ".join(
        _normalized_sql(call[1][0]) for call in recorder.calls if call[0] == "execute"
    )
    assert "video_jobs" not in downgrade_sql


def test_upgrade_downgrade_upgrade_keeps_the_same_backfill_contract(monkeypatch):
    migration = _load_migration()
    first_upgrade = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", first_upgrade)
    migration.upgrade()

    downgrade = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", downgrade)
    migration.downgrade()

    second_upgrade = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", second_upgrade)
    migration.upgrade()

    first_sql = [
        _normalized_sql(call[1][0])
        for call in first_upgrade.calls
        if call[0] == "execute"
    ]
    second_sql = [
        _normalized_sql(call[1][0])
        for call in second_upgrade.calls
        if call[0] == "execute"
    ]
    assert second_sql == first_sql
    assert all("update video_jobs" not in sql for sql in first_sql + second_sql)
    assert _normalized_sql(downgrade.calls[0][1][0]) == (
        "delete from canvas_graphs where reason = 'backfill'"
    )
