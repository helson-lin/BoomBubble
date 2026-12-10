"""Contract tests for migration 008 durable canvas task columns."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.config import Settings
from boombuble.db.models import JobTask

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_PATH = ROOT / "alembic" / "versions" / "008_canvas_tasks.py"

CANVAS_TASK_COLUMNS = [
    "source",
    "node_id",
    "kind",
    "batch_id",
    "batch_sequence",
    "run_scope",
    "client_request_id",
    "created_by_user_id",
    "retry_of_task_id",
    "cancel_requested_at",
    "cancellation_mode",
    "provider_task_id",
    "progress",
    "stage",
    "queued_at",
]


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load_migration():
    spec = importlib.util.spec_from_file_location("canvas_task_migration_008", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_adds_canvas_task_contract_without_replacing_pipeline_identity(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    added = [call[1][1] for call in recorder.calls if call[0] == "add_column"]
    assert [column.name for column in added] == CANVAS_TASK_COLUMNS

    source = added[0]
    assert source.nullable is False
    assert str(source.server_default.arg) == "pipeline"
    assert added[6].nullable is True  # Legacy tasks have no client request id.
    assert added[4].nullable is True  # NULL avoids colliding with legacy rows.
    assert added[12].nullable is False
    assert str(added[12].server_default.arg) == "0"

    execute_calls = [call for call in recorder.calls if call[0] == "execute"]
    assert len(execute_calls) == 1
    assert "queued_at = created_at" in str(execute_calls[0][1][0]).lower()

    unique_calls = [call for call in recorder.calls if call[0] == "create_unique_constraint"]
    assert unique_calls == [
        (
            "create_unique_constraint",
            (
                "uq_job_tasks_job_client_request_batch_sequence",
                "job_tasks",
                ["job_id", "client_request_id", "batch_sequence"],
            ),
            {},
        )
    ]
    assert not any(
        call[0] == "drop_constraint" and call[1][0] == "uq_job_tasks_job_task_version"
        for call in recorder.calls
    )


def test_downgrade_removes_only_canvas_task_contract(monkeypatch):
    migration = _load_migration()
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    dropped_columns = [call[1][1] for call in recorder.calls if call[0] == "drop_column"]
    assert dropped_columns == list(reversed(CANVAS_TASK_COLUMNS))
    assert not any(
        call[0] == "drop_constraint" and call[1][0] == "uq_job_tasks_job_task_version"
        for call in recorder.calls
    )


def test_job_task_model_and_settings_match_migration_contract():
    table = JobTask.__table__
    assert all(column in table.c for column in CANVAS_TASK_COLUMNS)

    unique_columns = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, sa.UniqueConstraint)
    }
    assert ("job_id", "task_name", "version") in unique_columns
    assert ("job_id", "client_request_id", "batch_sequence") in unique_columns

    settings = Settings(_env_file=None)
    assert settings.canvas_project_concurrency == 2
    assert settings.canvas_task_max_attempts == 3
