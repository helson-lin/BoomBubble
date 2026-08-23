"""Add normalized user emails and constrain permission roles.

Revision ID: 019
Revises: 018
Create Date: 2026-08-23
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "019"
down_revision: str | None = "018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.Text(), nullable=True))
    op.create_unique_constraint("uq_users_email", "users", ["email"])
    op.create_check_constraint(
        "ck_users_email_normalized",
        "users",
        "email IS NULL OR email = lower(email)",
    )
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('admin', 'user')",
    )
    op.create_check_constraint(
        "ck_project_members_role",
        "project_members",
        "role IN ('owner', 'admin', 'editor', 'operator', 'viewer')",
    )
    op.create_check_constraint(
        "ck_project_members_status",
        "project_members",
        "status IN ('active', 'revoked')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_project_members_status", "project_members", type_="check")
    op.drop_constraint("ck_project_members_role", "project_members", type_="check")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_constraint("ck_users_email_normalized", "users", type_="check")
    op.drop_constraint("uq_users_email", "users", type_="unique")
    op.drop_column("users", "email")
