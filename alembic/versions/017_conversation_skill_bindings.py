"""Add fixed-version conversation Skill bindings and AgentRun snapshots.

Revision ID: 017
Revises: 016
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "017"
down_revision: str | None = "016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversation_skill_bindings",
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column("skill_version", sa.Integer(), nullable=False),
        sa.Column("bound_by_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "bound_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("skill_version >= 1", name="ck_conversation_skill_bindings_version"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["skill_id", "skill_version"],
            ["creative_skill_versions.skill_id", "creative_skill_versions.version"],
            ondelete="CASCADE",
            name="fk_conversation_skill_binding_version",
        ),
        sa.ForeignKeyConstraint(["bound_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("conversation_id"),
    )
    op.create_index(
        "ix_conversation_skill_bindings_skill_id",
        "conversation_skill_bindings",
        ["skill_id"],
    )
    op.create_index(
        "ix_conversation_skill_bindings_bound_by_user_id",
        "conversation_skill_bindings",
        ["bound_by_user_id"],
    )
    op.add_column("agent_runs", sa.Column("skill_id", sa.UUID(), nullable=True))
    op.add_column("agent_runs", sa.Column("skill_version", sa.Integer(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column(
            "skill_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index("ix_agent_runs_skill_id", "agent_runs", ["skill_id"])
    op.create_check_constraint(
        "ck_agent_runs_skill_version",
        "agent_runs",
        "skill_version IS NULL OR skill_version >= 1",
    )


def downgrade() -> None:
    op.drop_constraint("ck_agent_runs_skill_version", "agent_runs", type_="check")
    op.drop_index("ix_agent_runs_skill_id", table_name="agent_runs")
    op.drop_column("agent_runs", "skill_snapshot")
    op.drop_column("agent_runs", "skill_version")
    op.drop_column("agent_runs", "skill_id")
    op.drop_index(
        "ix_conversation_skill_bindings_bound_by_user_id",
        table_name="conversation_skill_bindings",
    )
    op.drop_index(
        "ix_conversation_skill_bindings_skill_id",
        table_name="conversation_skill_bindings",
    )
    op.drop_table("conversation_skill_bindings")
