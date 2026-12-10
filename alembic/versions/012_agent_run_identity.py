"""Add explicit Agent run identity, actor and request scope.

Revision ID: 012
Revises: 011
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "012"
down_revision: str | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("job_id", sa.UUID(), nullable=True))
    op.add_column("agent_runs", sa.Column("created_by_user_id", sa.UUID(), nullable=True))
    op.add_column("agent_runs", sa.Column("trigger_message_id", sa.UUID(), nullable=True))
    op.add_column("agent_runs", sa.Column("assistant_message_id", sa.UUID(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column(
            "execution_mode",
            sa.Text(),
            nullable=False,
            server_default="analyze",
        ),
    )
    op.add_column("agent_runs", sa.Column("client_request_id", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_agent_runs_job_id",
        "agent_runs",
        "video_jobs",
        ["job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_runs_created_by_user_id",
        "agent_runs",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_runs_trigger_message_id",
        "agent_runs",
        "messages",
        ["trigger_message_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_runs_assistant_message_id",
        "agent_runs",
        "messages",
        ["assistant_message_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_agent_runs_job_id", "agent_runs", ["job_id"])
    op.create_index(
        "ix_agent_runs_created_by_user_id",
        "agent_runs",
        ["created_by_user_id"],
    )
    op.create_index(
        "ix_agent_runs_trigger_message_id",
        "agent_runs",
        ["trigger_message_id"],
    )
    op.create_index(
        "ix_agent_runs_assistant_message_id",
        "agent_runs",
        ["assistant_message_id"],
    )
    op.create_unique_constraint(
        "uq_agent_runs_project_client_request",
        "agent_runs",
        ["project_id", "client_request_id"],
    )
    # Historical message_id values were written as the triggering user
    # message. Assistant rows cannot be inferred safely for every legacy row.
    op.execute("UPDATE agent_runs SET trigger_message_id = message_id WHERE message_id IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint(
        "uq_agent_runs_project_client_request",
        "agent_runs",
        type_="unique",
    )
    op.drop_index("ix_agent_runs_assistant_message_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_trigger_message_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_created_by_user_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_job_id", table_name="agent_runs")
    op.drop_constraint(
        "fk_agent_runs_assistant_message_id",
        "agent_runs",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_agent_runs_trigger_message_id",
        "agent_runs",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_agent_runs_created_by_user_id",
        "agent_runs",
        type_="foreignkey",
    )
    op.drop_constraint("fk_agent_runs_job_id", "agent_runs", type_="foreignkey")
    op.drop_column("agent_runs", "client_request_id")
    op.drop_column("agent_runs", "execution_mode")
    op.drop_column("agent_runs", "assistant_message_id")
    op.drop_column("agent_runs", "trigger_message_id")
    op.drop_column("agent_runs", "created_by_user_id")
    op.drop_column("agent_runs", "job_id")
