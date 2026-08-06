"""add durable projects and attach video jobs

Revision ID: 003
Revises: 002
Create Date: 2026-08-06

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "003"
down_revision: str | None = "002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.Text(), nullable=False, server_default="未命名项目"),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_projects_owner_user_id", "projects", ["owner_user_id"])
    op.create_index("ix_projects_status", "projects", ["status"])

    # Existing video_jobs were already shown as project cards. Preserve them as
    # one-project/one-job workspaces so no data disappears during migration.
    op.add_column(
        "video_jobs",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_video_jobs_project_id", "video_jobs", ["project_id"])
    op.create_foreign_key(
        "fk_video_jobs_project_id_projects",
        "video_jobs",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.execute(
        sa.text(
            """
            INSERT INTO projects (id, owner_user_id, name, status, created_at, updated_at)
            SELECT md5('boombuble-project:' || id::text)::uuid,
                   (SELECT id FROM users ORDER BY created_at LIMIT 1),
                   COALESCE(NULLIF(product_brief ->> 'product_name', ''), '未命名项目'),
                   'active',
                   MIN(created_at),
                   MAX(updated_at)
            FROM video_jobs
            GROUP BY id, product_brief ->> 'product_name'
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE video_jobs
            SET project_id = md5('boombuble-project:' || id::text)::uuid
            WHERE project_id IS NULL
            """
        )
    )
    op.alter_column("video_jobs", "project_id", nullable=False)


def downgrade() -> None:
    op.drop_constraint("fk_video_jobs_project_id_projects", "video_jobs", type_="foreignkey")
    op.drop_index("ix_video_jobs_project_id", table_name="video_jobs")
    op.drop_column("video_jobs", "project_id")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_index("ix_projects_owner_user_id", table_name="projects")
    op.drop_table("projects")
