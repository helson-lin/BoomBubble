"""Link Agent tasks to runs and persist media budget totals.

Revision ID: 011
Revises: 010
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "011"
down_revision: str | None = "010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "job_tasks",
        sa.Column("agent_run_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_job_tasks_agent_run_id",
        "job_tasks",
        "agent_runs",
        ["agent_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_job_tasks_agent_run_id", "job_tasks", ["agent_run_id"])
    op.add_column("agent_runs", sa.Column("media_cost_cny", sa.Float(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("media_cost_unknown", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "agent_runs",
        sa.Column("media_task_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "media_task_count")
    op.drop_column("agent_runs", "media_cost_unknown")
    op.drop_column("agent_runs", "media_cost_cny")
    op.drop_index("ix_job_tasks_agent_run_id", table_name="job_tasks")
    op.drop_constraint("fk_job_tasks_agent_run_id", "job_tasks", type_="foreignkey")
    op.drop_column("job_tasks", "agent_run_id")
