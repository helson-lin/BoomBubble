"""backfill execution, membership and conversation links for legacy rows

Revision ID: 005
Revises: 004
Create Date: 2026-08-06

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO project_members (project_id, user_id, role, status, joined_at)
            SELECT p.id, p.owner_user_id, 'owner', 'active', p.created_at
            FROM projects p
            WHERE p.owner_user_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM project_members pm
                  WHERE pm.project_id = p.id AND pm.user_id = p.owner_user_id
              )
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO project_runs (
                id, project_id, triggered_by_user_id, run_type, status,
                input_snapshot, config_snapshot, error_message,
                started_at, finished_at, created_at
            )
            SELECT md5('boombuble-run:' || j.id::text)::uuid,
                   j.project_id,
                   p.owner_user_id,
                   COALESCE(NULLIF(j.metadata ->> 'work_mode', ''), 'pipeline'),
                   lower(j.status),
                   j.product_brief,
                   j.metadata,
                   j.error_message,
                   CASE WHEN j.status NOT IN ('CREATED', 'READY') THEN j.created_at ELSE NULL END,
                   CASE WHEN j.status IN ('READY', 'PUBLISHED') THEN j.updated_at ELSE NULL END,
                   j.created_at
            FROM video_jobs j
            JOIN projects p ON p.id = j.project_id
            WHERE NOT EXISTS (
                SELECT 1 FROM project_runs existing
                WHERE existing.id = md5('boombuble-run:' || j.id::text)::uuid
            )
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE video_jobs
            SET run_id = md5('boombuble-run:' || video_jobs.id::text)::uuid
            WHERE run_id IS NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO conversations (id, project_id, created_at, updated_at)
            SELECT md5('boombuble-conversation:' || p.id::text)::uuid,
                   p.id,
                   p.created_at,
                   p.updated_at
            FROM projects p
            WHERE NOT EXISTS (
                SELECT 1 FROM conversations c WHERE c.project_id = p.id
            )
            """
        )
    )


def downgrade() -> None:
    # This revision is an idempotent backfill.  The same deterministic rows
    # may have been created by 004 on a fresh database, so a downgrade cannot
    # safely distinguish rows introduced here from legitimate domain data.
    # Keep the data and only move Alembic's version marker backward.
    pass
