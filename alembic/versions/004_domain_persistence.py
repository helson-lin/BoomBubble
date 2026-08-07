"""add asset ownership, execution, collaboration and audit persistence

Revision ID: 004
Revises: 003
Create Date: 2026-08-06

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps(table: str) -> None:
    op.create_index(f"ix_{table}_created_at", table, ["created_at"])


def upgrade() -> None:
    op.create_table(
        "project_members",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False, server_default="viewer"),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("invited_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("project_id", "user_id"),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_members_project_user"),
    )
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])
    op.execute(
        sa.text(
            """
            INSERT INTO project_members (project_id, user_id, role, status, joined_at)
            SELECT p.id, p.owner_user_id, 'owner', 'active', p.created_at
            FROM projects p
            WHERE p.owner_user_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM project_members pm
                  WHERE pm.project_id = p.id AND pm.user_id = p.owner_user_id
              )
            """
        )
    )

    op.create_table(
        "project_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("triggered_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("parent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_type", sa.Text(), nullable=False, server_default="pipeline"),
        sa.Column("status", sa.Text(), nullable=False, server_default="created"),
        sa.Column(
            "input_snapshot",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "config_snapshot",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triggered_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_run_id"], ["project_runs.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_project_runs_project_id", "project_runs", ["project_id"])
    op.create_index("ix_project_runs_status", "project_runs", ["status"])
    _timestamps("project_runs")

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

    op.add_column("video_jobs", sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index("ix_video_jobs_run_id", "video_jobs", ["run_id"])
    op.create_foreign_key(
        "fk_video_jobs_run_id_project_runs",
        "video_jobs",
        "project_runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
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

    op.create_table(
        "assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("artifact_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source", sa.Text(), nullable=False, server_default="upload"),
        sa.Column("kind", sa.Text(), nullable=False, server_default="image"),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=True),
        sa.Column("uri", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("storage_backend", sa.Text(), nullable=False, server_default="local"),
        sa.Column("mime_type", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checksum", sa.Text(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_assets_owner_user_id", "assets", ["owner_user_id"])
    op.create_index("ix_assets_project_id", "assets", ["project_id"])
    op.create_index("ix_assets_artifact_id", "assets", ["artifact_id"])
    op.create_index("ix_assets_kind", "assets", ["kind"])
    op.create_index("ix_assets_checksum", "assets", ["checksum"])
    op.create_index("ix_assets_deleted_at", "assets", ["deleted_at"])
    _timestamps("assets")

    # Preserve previously generated artifacts in the canonical asset library.
    op.execute(
        sa.text(
            """
            INSERT INTO assets (
                id, owner_user_id, project_id, artifact_id, source, kind, name, uri,
                storage_key, storage_backend, mime_type, size_bytes, metadata, created_at
            )
            SELECT md5('boombuble-artifact-asset:' || a.id::text)::uuid,
                   p.owner_user_id,
                   j.project_id,
                   a.id,
                   'generated',
                   CASE
                       WHEN lower(a.uri) ~ '\\.(mp4|webm|mov)(\\?|$)'
                            OR a.artifact_type = 'video' THEN 'video'
                       WHEN lower(a.uri) ~ '\\.(wav|mp3|m4a|aac)(\\?|$)'
                            OR a.artifact_type = 'audio' THEN 'audio'
                       WHEN lower(a.uri) ~ '\\.(jpg|jpeg|png|webp|gif)(\\?|$)' THEN 'image'
                       ELSE 'other'
                   END,
                   COALESCE(NULLIF(a.metadata ->> 'name', ''), a.artifact_type),
                   a.uri,
                   CASE
                       WHEN a.uri LIKE 's3://%' THEN split_part(substring(a.uri from 6), '/', 2)
                       ELSE NULL
                   END,
                   CASE WHEN a.uri LIKE 's3://%' THEN 's3' ELSE 'local' END,
                   NULL,
                   0,
                   a.metadata,
                   a.created_at
            FROM artifacts a
            JOIN video_jobs j ON j.id = a.job_id
            JOIN projects p ON p.id = j.project_id
            WHERE NOT EXISTS (
                SELECT 1 FROM assets existing WHERE existing.artifact_id = a.id
            )
            """
        )
    )

    # A deployment may already contain duplicate logical task rows from the
    # pre-004 retry implementation. Keep the newest row before adding the
    # uniqueness guarantee used by the worker claim path.
    op.execute(
        sa.text(
            """
            DELETE FROM job_tasks duplicate
            USING job_tasks keeper
            WHERE duplicate.job_id = keeper.job_id
              AND duplicate.task_name = keeper.task_name
              AND duplicate.version = keeper.version
              AND duplicate.id <> keeper.id
              AND duplicate.created_at < keeper.created_at
            """
        )
    )

    # Preserve uploaded/reference URIs already embedded in product briefs.
    op.execute(
        sa.text(
            """
            INSERT INTO assets (
                id, owner_user_id, project_id, source, kind, name, uri,
                storage_key, storage_backend, mime_type, size_bytes, metadata, created_at
            )
            SELECT md5('boombuble-reference-asset:' || j.id::text || ':' || ref.uri)::uuid,
                   p.owner_user_id,
                   j.project_id,
                   'reference',
                   'image',
                   '项目参考图',
                   ref.uri,
                   NULL,
                   CASE WHEN ref.uri LIKE 's3://%' THEN 's3' ELSE 'local' END,
                   NULL,
                   0,
                   jsonb_build_object('backfilled', true),
                   j.created_at
            FROM video_jobs j
            JOIN projects p ON p.id = j.project_id
            CROSS JOIN LATERAL jsonb_array_elements_text(
                COALESCE(j.product_brief -> 'assets' -> 'images', '[]'::jsonb)
            ) AS ref(uri)
            WHERE ref.uri <> ''
              AND NOT EXISTS (
                  SELECT 1 FROM assets existing
                  WHERE existing.uri = ref.uri AND existing.project_id = j.project_id
              )
            """
        )
    )

    op.create_unique_constraint("uq_assets_artifact_id", "assets", ["artifact_id"])

    op.create_unique_constraint(
        "uq_job_tasks_job_task_version",
        "job_tasks",
        ["job_id", "task_name", "version"],
    )
    op.add_column("job_tasks", sa.Column("lease_token", sa.Text(), nullable=True))
    op.add_column("artifacts", sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("artifacts", sa.Column("dedupe_key", sa.Text(), nullable=True))
    op.create_index("ix_artifacts_task_id", "artifacts", ["task_id"])
    op.create_unique_constraint("uq_artifacts_dedupe_key", "artifacts", ["dedupe_key"])
    op.create_foreign_key(
        "fk_artifacts_task_id_job_tasks",
        "artifacts",
        "job_tasks",
        ["task_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "job_task_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("worker_id", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="running"),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["task_id"], ["job_tasks.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("task_id", "attempt_no", name="uq_job_task_attempt_no"),
    )
    op.create_index("ix_job_task_attempts_task_id", "job_task_attempts", ["task_id"])

    op.add_column(
        "quality_scores",
        sa.Column("artifact_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_quality_scores_artifact_id", "quality_scores", ["artifact_id"])
    op.create_foreign_key(
        "fk_quality_scores_artifact_id_artifacts",
        "quality_scores",
        "artifacts",
        ["artifact_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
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
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_conversations_project_id", "conversations", ["project_id"])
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

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="completed"),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_messages_sequence"),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])

    op.create_table(
        "agent_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="running"),
        sa.Column("provider", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_agent_runs_project_id", "agent_runs", ["project_id"])
    op.create_index("ix_agent_runs_conversation_id", "agent_runs", ["conversation_id"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    op.create_table(
        "agent_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("tool_name", sa.Text(), nullable=True),
        sa.Column(
            "input_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "output_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("agent_run_id", "sequence", name="uq_agent_events_sequence"),
    )
    op.create_index("ix_agent_events_agent_run_id", "agent_events", ["agent_run_id"])

    op.create_table(
        "canvas_graphs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("style_lock", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("project_id", "version", name="uq_canvas_graph_project_version"),
    )
    op.create_index("ix_canvas_graphs_project_id", "canvas_graphs", ["project_id"])

    op.create_table(
        "canvas_nodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("graph_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("node_type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column(
            "config_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="idle"),
        sa.Column("position_x", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("position_y", sa.Numeric(12, 3), nullable=False, server_default="0"),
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
        sa.ForeignKeyConstraint(["graph_id"], ["canvas_graphs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_canvas_nodes_graph_id", "canvas_nodes", ["graph_id"])

    op.create_table(
        "canvas_edges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("graph_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("from_node_id", sa.Text(), nullable=False),
        sa.Column("to_node_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["graph_id"], ["canvas_graphs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_canvas_edges_graph_id", "canvas_edges", ["graph_id"])

    op.create_table(
        "outbox_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("aggregate_type", sa.Text(), nullable=False),
        sa.Column("aggregate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_outbox_events_aggregate_id", "outbox_events", ["aggregate_id"])
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=True),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_resource_id", "audit_logs", ["resource_id"])

    op.create_table(
        "user_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("device_name", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_index("ix_audit_logs_resource_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_user_id", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_outbox_events_status", table_name="outbox_events")
    op.drop_index("ix_outbox_events_aggregate_id", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_canvas_edges_graph_id", table_name="canvas_edges")
    op.drop_table("canvas_edges")
    op.drop_index("ix_canvas_nodes_graph_id", table_name="canvas_nodes")
    op.drop_table("canvas_nodes")
    op.drop_index("ix_canvas_graphs_project_id", table_name="canvas_graphs")
    op.drop_table("canvas_graphs")
    op.drop_index("ix_agent_events_agent_run_id", table_name="agent_events")
    op.drop_table("agent_events")
    op.drop_index("ix_agent_runs_status", table_name="agent_runs")
    op.drop_index("ix_agent_runs_conversation_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_project_id", table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index("ix_messages_conversation_id", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_conversations_project_id", table_name="conversations")
    op.drop_table("conversations")
    op.drop_constraint(
        "fk_quality_scores_artifact_id_artifacts",
        "quality_scores",
        type_="foreignkey",
    )
    op.drop_index("ix_quality_scores_artifact_id", table_name="quality_scores")
    op.drop_column("quality_scores", "artifact_id")
    op.drop_index("ix_job_task_attempts_task_id", table_name="job_task_attempts")
    op.drop_table("job_task_attempts")
    op.drop_constraint("uq_job_tasks_job_task_version", "job_tasks", type_="unique")
    op.drop_column("job_tasks", "lease_token")
    op.drop_constraint("fk_artifacts_task_id_job_tasks", "artifacts", type_="foreignkey")
    op.drop_constraint("uq_artifacts_dedupe_key", "artifacts", type_="unique")
    op.drop_index("ix_artifacts_task_id", table_name="artifacts")
    op.drop_column("artifacts", "dedupe_key")
    op.drop_column("artifacts", "task_id")
    op.drop_index("ix_assets_created_at", table_name="assets")
    op.drop_constraint("uq_assets_artifact_id", "assets", type_="unique")
    op.drop_index("ix_assets_deleted_at", table_name="assets")
    op.drop_index("ix_assets_checksum", table_name="assets")
    op.drop_index("ix_assets_kind", table_name="assets")
    op.drop_index("ix_assets_artifact_id", table_name="assets")
    op.drop_index("ix_assets_project_id", table_name="assets")
    op.drop_index("ix_assets_owner_user_id", table_name="assets")
    op.drop_table("assets")
    op.drop_constraint("fk_video_jobs_run_id_project_runs", "video_jobs", type_="foreignkey")
    op.drop_index("ix_video_jobs_run_id", table_name="video_jobs")
    op.drop_column("video_jobs", "run_id")
    op.drop_index("ix_project_runs_created_at", table_name="project_runs")
    op.drop_index("ix_project_runs_status", table_name="project_runs")
    op.drop_index("ix_project_runs_project_id", table_name="project_runs")
    op.drop_table("project_runs")
    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_table("project_members")
