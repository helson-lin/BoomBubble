"""Add durable Agent task-wait checkpoints and resume generations.

Revision ID: 014
Revises: 013
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "014"
down_revision: str | None = "013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("wait_reason", sa.Text(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column(
            "checkpoint_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "agent_runs",
        sa.Column("resume_generation", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "agent_runs", sa.Column("resume_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "agent_runs", sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "agent_run_tasks",
        sa.Column("agent_run_id", sa.UUID(), nullable=False),
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("node_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"], ["agent_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["task_id"], ["job_tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("agent_run_id", "task_id"),
    )
    op.create_index("ix_agent_run_tasks_task_id", "agent_run_tasks", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_run_tasks_task_id", table_name="agent_run_tasks")
    op.drop_table("agent_run_tasks")
    op.drop_column("agent_runs", "last_event_at")
    op.drop_column("agent_runs", "resume_requested_at")
    op.drop_column("agent_runs", "resume_generation")
    op.drop_column("agent_runs", "checkpoint_json")
    op.drop_column("agent_runs", "wait_reason")
