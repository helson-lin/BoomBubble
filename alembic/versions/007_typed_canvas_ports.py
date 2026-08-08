"""persist resolved typed canvas ports

Revision ID: 007
Revises: 006
Create Date: 2026-08-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "007"
down_revision: str | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("canvas_edges", sa.Column("from_port", sa.Text(), nullable=True))
    op.add_column("canvas_edges", sa.Column("to_port", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("canvas_edges", "to_port")
    op.drop_column("canvas_edges", "from_port")
