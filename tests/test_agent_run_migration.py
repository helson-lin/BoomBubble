"""Contract tests for Agent run identity and lifecycle migrations."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from boombuble.db.models import AgentRun

ROOT = Path(__file__).resolve().parents[1]
IDENTITY_MIGRATION = ROOT / "alembic" / "versions" / "012_agent_run_identity.py"
APPROVAL_MIGRATION = ROOT / "alembic" / "versions" / "013_agent_approvals.py"
LIFECYCLE_MIGRATION = ROOT / "alembic" / "versions" / "014_agent_run_lifecycle.py"
COST_MIGRATION = ROOT / "alembic" / "versions" / "015_agent_run_costs.py"


class _OperationsRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str):
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, args, kwargs))

        return record


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_identity_migration_adds_explicit_message_actor_and_scope(monkeypatch):
    migration = _load(IDENTITY_MIGRATION, "agent_run_identity_012")
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    columns = [call[1][1] for call in recorder.calls if call[0] == "add_column"]
    assert [column.name for column in columns] == [
        "job_id",
        "created_by_user_id",
        "trigger_message_id",
        "assistant_message_id",
        "execution_mode",
        "client_request_id",
    ]
    assert columns[4].nullable is False
    assert str(columns[4].server_default.arg) == "analyze"

    foreign_keys = [call[1][0] for call in recorder.calls if call[0] == "create_foreign_key"]
    assert foreign_keys == [
        "fk_agent_runs_job_id",
        "fk_agent_runs_created_by_user_id",
        "fk_agent_runs_trigger_message_id",
        "fk_agent_runs_assistant_message_id",
    ]
    statements = [str(call[1][0]).lower() for call in recorder.calls if call[0] == "execute"]
    assert statements == [
        "update agent_runs set trigger_message_id = message_id where message_id is not null"
    ]


def test_identity_model_and_downgrade_match_contract(monkeypatch):
    migration = _load(IDENTITY_MIGRATION, "agent_run_identity_012_down")
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    dropped = [call[1][1] for call in recorder.calls if call[0] == "drop_column"]
    assert dropped == [
        "client_request_id",
        "execution_mode",
        "assistant_message_id",
        "trigger_message_id",
        "created_by_user_id",
        "job_id",
    ]
    table = AgentRun.__table__
    for name in (
        "job_id",
        "created_by_user_id",
        "trigger_message_id",
        "assistant_message_id",
        "execution_mode",
        "client_request_id",
    ):
        assert name in table.c
    unique_columns = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, sa.UniqueConstraint)
    }
    assert ("project_id", "client_request_id") in unique_columns


def test_approval_migration_creates_durable_single_use_scope(monkeypatch):
    migration = _load(APPROVAL_MIGRATION, "agent_approval_013")
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    create = next(call for call in recorder.calls if call[0] == "create_table")
    assert create[1][0] == "agent_approvals"
    columns = {
        item.name: item
        for item in create[1][1:]
        if isinstance(item, sa.Column)
    }
    assert {
        "id",
        "project_id",
        "conversation_id",
        "issued_by_run_id",
        "source_message_id",
        "operation",
        "target",
        "canvas_revision",
        "fingerprint",
        "status",
        "decision",
        "consumed_by_run_id",
        "expires_at",
        "consumed_at",
    }.issubset(columns)
    assert isinstance(columns["max_cost_cny"].type, sa.Numeric)


def test_lifecycle_migration_adds_checkpoint_generation_and_task_links(monkeypatch):
    migration = _load(LIFECYCLE_MIGRATION, "agent_lifecycle_014")
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    columns = [call[1][1].name for call in recorder.calls if call[0] == "add_column"]
    assert columns == [
        "wait_reason",
        "checkpoint_json",
        "resume_generation",
        "resume_requested_at",
        "last_event_at",
    ]
    table = next(
        call for call in recorder.calls if call[0] == "create_table"
    )
    assert table[1][0] == "agent_run_tasks"


def test_cost_migration_separates_estimate_settlement_and_unknown(monkeypatch):
    migration = _load(COST_MIGRATION, "agent_costs_015")
    recorder = _OperationsRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    columns = {
        call[1][1].name: call[1][1]
        for call in recorder.calls
        if call[0] == "add_column"
    }
    assert {
        "media_output_count",
        "media_estimated_cost_cny",
        "media_settled_cost_cny",
        "llm_estimated_cost_cny",
        "llm_cost_unknown",
        "unknown_cost_sources",
        "rate_snapshot",
    } == set(columns)
    assert isinstance(columns["media_estimated_cost_cny"].type, sa.Numeric)
    assert isinstance(columns["media_settled_cost_cny"].type, sa.Numeric)
