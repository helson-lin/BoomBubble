"""add canvas revision metadata and backfill legacy canvas heads

Revision ID: 007
Revises: 006
Create Date: 2026-08-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "007"
down_revision: str | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_LEGACY_HEADS = """
ranked_legacy_jobs AS (
    SELECT j.id AS job_id,
           j.project_id,
           p.owner_user_id,
           j.metadata,
           j.updated_at,
           ROW_NUMBER() OVER (
               PARTITION BY j.project_id
               ORDER BY j.updated_at DESC, j.created_at DESC, j.id DESC
           ) AS candidate_rank,
           CASE
               WHEN COALESCE(j.metadata ->> 'free_graph_revision', '')
                    ~ '^[1-9][0-9]{0,8}$'
               THEN (j.metadata ->> 'free_graph_revision')::integer
               ELSE 1
           END AS graph_version
    FROM video_jobs j
    JOIN projects p ON p.id = j.project_id
    WHERE COALESCE(NULLIF(j.metadata ->> 'work_mode', ''), 'pipeline')
          IN ('free', 'agent')
),
legacy_heads AS (
    SELECT *
    FROM ranked_legacy_jobs
    WHERE candidate_rank = 1
)
"""


def upgrade() -> None:
    op.add_column(
        "canvas_graphs",
        sa.Column("reason", sa.Text(), nullable=False, server_default="edit"),
    )
    op.add_column(
        "canvas_graphs",
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_canvas_graphs_created_by_user_id_users",
        "canvas_graphs",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # A project may have several legacy jobs. The most recently updated
    # free/agent job is the deterministic source, and projects that already
    # have normalized revisions remain authoritative and are left untouched.
    op.execute(
        sa.text(
            f"""
            WITH {_LEGACY_HEADS}
            INSERT INTO canvas_graphs (
                id, project_id, version, style_lock, reason,
                created_by_user_id, created_at
            )
            SELECT md5(
                       'boombuble-canvas-graph:' || h.project_id::text || ':' ||
                       h.graph_version::text
                   )::uuid,
                   h.project_id,
                   h.graph_version,
                   NULLIF(
                       COALESCE(
                           h.metadata #>> '{{free_graph,styleLock}}',
                           h.metadata #>> '{{free_graph,style_lock}}'
                       ),
                       ''
                   ),
                   'backfill',
                   h.owner_user_id,
                   h.updated_at
            FROM legacy_heads h
            WHERE NOT EXISTS (
                SELECT 1
                FROM canvas_graphs existing
                WHERE existing.project_id = h.project_id
            )
            """
        )
    )

    op.execute(
        sa.text(
            f"""
            WITH {_LEGACY_HEADS}
            INSERT INTO canvas_nodes (
                id, graph_id, client_id, node_type, title, config_json,
                status, position_x, position_y, created_at, updated_at
            )
            SELECT md5(
                       'boombuble-canvas-node:' || g.id::text || ':' ||
                       node.ordinality::text
                   )::uuid,
                   g.id,
                   node.value ->> 'id',
                   COALESCE(NULLIF(node.value ->> 'kind', ''), 'text'),
                   NULLIF(node.value ->> 'title', ''),
                   node.value,
                   COALESCE(NULLIF(node.value ->> 'status', ''), 'idle'),
                   CASE
                       WHEN jsonb_typeof(node.value -> 'x') = 'number'
                       THEN (node.value ->> 'x')::numeric
                       ELSE 0
                   END,
                   CASE
                       WHEN jsonb_typeof(node.value -> 'y') = 'number'
                       THEN (node.value ->> 'y')::numeric
                       ELSE 0
                   END,
                   h.updated_at,
                   h.updated_at
            FROM legacy_heads h
            JOIN canvas_graphs g
              ON g.id = md5(
                    'boombuble-canvas-graph:' || h.project_id::text || ':' ||
                    h.graph_version::text
                 )::uuid
             AND g.reason = 'backfill'
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE
                    WHEN jsonb_typeof(h.metadata #> '{{free_graph,nodes}}') = 'array'
                    THEN h.metadata #> '{{free_graph,nodes}}'
                    ELSE '[]'::jsonb
                END
            ) WITH ORDINALITY AS node(value, ordinality)
            WHERE NULLIF(node.value ->> 'id', '') IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM canvas_nodes existing
                  WHERE existing.id = md5(
                      'boombuble-canvas-node:' || g.id::text || ':' ||
                      node.ordinality::text
                  )::uuid
              )
            """
        )
    )

    op.execute(
        sa.text(
            f"""
            WITH {_LEGACY_HEADS}
            INSERT INTO canvas_edges (
                id, graph_id, client_id, from_node_id, to_node_id, created_at
            )
            SELECT md5(
                       'boombuble-canvas-edge:' || g.id::text || ':' ||
                       edge.ordinality::text
                   )::uuid,
                   g.id,
                   COALESCE(edge.value ->> 'id', ''),
                   COALESCE(edge.value ->> 'from', ''),
                   COALESCE(edge.value ->> 'to', ''),
                   h.updated_at
            FROM legacy_heads h
            JOIN canvas_graphs g
              ON g.id = md5(
                    'boombuble-canvas-graph:' || h.project_id::text || ':' ||
                    h.graph_version::text
                 )::uuid
             AND g.reason = 'backfill'
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE
                    WHEN jsonb_typeof(h.metadata #> '{{free_graph,edges}}') = 'array'
                    THEN h.metadata #> '{{free_graph,edges}}'
                    ELSE '[]'::jsonb
                END
            ) WITH ORDINALITY AS edge(value, ordinality)
            WHERE NOT EXISTS (
                SELECT 1
                FROM canvas_edges existing
                WHERE existing.id = md5(
                    'boombuble-canvas-edge:' || g.id::text || ':' ||
                    edge.ordinality::text
                )::uuid
            )
            """
        )
    )


def downgrade() -> None:
    # The legacy JSON is deliberately never mutated. Remove only revisions
    # identifiable as migration-owned so a later re-upgrade reconstructs the
    # same graph (including its backfill reason) from the same source job.
    op.execute(sa.text("DELETE FROM canvas_graphs WHERE reason = 'backfill'"))
    op.drop_constraint(
        "fk_canvas_graphs_created_by_user_id_users",
        "canvas_graphs",
        type_="foreignkey",
    )
    op.drop_column("canvas_graphs", "created_by_user_id")
    op.drop_column("canvas_graphs", "reason")
