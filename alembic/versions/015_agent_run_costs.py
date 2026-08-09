"""Add explicit estimated, settled and unknown Agent cost stages.

Revision ID: 015
Revises: 014
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "015"
down_revision: str | None = "014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("media_output_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "agent_runs", sa.Column("media_estimated_cost_cny", sa.Numeric(14, 6), nullable=True)
    )
    op.add_column(
        "agent_runs", sa.Column("media_settled_cost_cny", sa.Numeric(14, 6), nullable=True)
    )
    op.add_column(
        "agent_runs", sa.Column("llm_estimated_cost_cny", sa.Numeric(14, 6), nullable=True)
    )
    op.add_column(
        "agent_runs",
        sa.Column("llm_cost_unknown", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "agent_runs",
        sa.Column(
            "unknown_cost_sources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "agent_runs",
        sa.Column(
            "rate_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "rate_snapshot")
    op.drop_column("agent_runs", "unknown_cost_sources")
    op.drop_column("agent_runs", "llm_cost_unknown")
    op.drop_column("agent_runs", "llm_estimated_cost_cny")
    op.drop_column("agent_runs", "media_settled_cost_cny")
    op.drop_column("agent_runs", "media_estimated_cost_cny")
    op.drop_column("agent_runs", "media_output_count")
