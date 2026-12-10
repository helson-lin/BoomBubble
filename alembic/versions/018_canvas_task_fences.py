"""Add project-scoped canvas task write fences.

Revision ID: 018
Revises: 017
Create Date: 2026-08-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "018"
down_revision: str | None = "017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "canvas_task_fences",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("node_id", sa.Text(), nullable=False),
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["job_tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["video_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", "node_id"),
        sa.UniqueConstraint("task_id", name="uq_canvas_task_fences_task_id"),
    )
    op.create_index(
        "ix_canvas_task_fences_job_id",
        "canvas_task_fences",
        ["job_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_canvas_task_fences_job_id", table_name="canvas_task_fences")
    op.drop_table("canvas_task_fences")
