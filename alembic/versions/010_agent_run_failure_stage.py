"""agent_runs.failure_stage for decide/tool failure attribution

Revision ID: 010
Revises: 009
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "010"
down_revision: str | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("failure_stage", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "failure_stage")
