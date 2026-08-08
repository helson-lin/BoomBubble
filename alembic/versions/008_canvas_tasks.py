"""extend job tasks for durable canvas execution

Revision ID: 008
Revises: 007
Create Date: 2026-08-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "008"
down_revision: str | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Canvas-specific identifiers stay nullable so legacy pipeline rows remain
    # valid and continue to use their existing task_name/version identity.
    op.add_column(
        "job_tasks",
        sa.Column("source", sa.Text(), nullable=False, server_default="pipeline"),
    )
    op.add_column("job_tasks", sa.Column("node_id", sa.Text(), nullable=True))
    op.add_column("job_tasks", sa.Column("kind", sa.Text(), nullable=True))
    op.add_column(
        "job_tasks",
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("job_tasks", sa.Column("batch_sequence", sa.Integer(), nullable=True))
    op.add_column("job_tasks", sa.Column("run_scope", sa.Text(), nullable=True))
    op.add_column("job_tasks", sa.Column("client_request_id", sa.Text(), nullable=True))
    op.add_column(
        "job_tasks",
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "job_tasks",
        sa.Column("retry_of_task_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "job_tasks",
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("job_tasks", sa.Column("cancellation_mode", sa.Text(), nullable=True))
    op.add_column("job_tasks", sa.Column("provider_task_id", sa.Text(), nullable=True))
    op.add_column(
        "job_tasks",
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("job_tasks", sa.Column("stage", sa.Text(), nullable=True))
    op.add_column(
        "job_tasks",
        sa.Column(
            "queued_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.execute(sa.text("UPDATE job_tasks SET queued_at = created_at WHERE queued_at IS NULL"))
    op.alter_column(
        "job_tasks",
        "queued_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )

    op.create_foreign_key(
        "fk_job_tasks_created_by_user_id_users",
        "job_tasks",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_job_tasks_retry_of_task_id_job_tasks",
        "job_tasks",
        "job_tasks",
        ["retry_of_task_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_job_tasks_job_client_request_batch_sequence",
        "job_tasks",
        ["job_id", "client_request_id", "batch_sequence"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_job_tasks_job_client_request_batch_sequence",
        "job_tasks",
        type_="unique",
    )
    op.drop_constraint(
        "fk_job_tasks_retry_of_task_id_job_tasks",
        "job_tasks",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_job_tasks_created_by_user_id_users",
        "job_tasks",
        type_="foreignkey",
    )
    for column_name in (
        "queued_at",
        "stage",
        "progress",
        "provider_task_id",
        "cancellation_mode",
        "cancel_requested_at",
        "retry_of_task_id",
        "created_by_user_id",
        "client_request_id",
        "run_scope",
        "batch_sequence",
        "batch_id",
        "kind",
        "node_id",
        "source",
    ):
        op.drop_column("job_tasks", column_name)
