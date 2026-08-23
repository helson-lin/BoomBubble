"""Separate user profiles, password credentials and external identities.

Revision ID: 020
Revises: 019
Create Date: 2026-08-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "020"
down_revision: str | None = "019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("avatar_url", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "user_password_credentials",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "password_updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.execute(
        sa.text(
            """
            INSERT INTO user_password_credentials (
                user_id, password_hash, password_updated_at, created_at, updated_at
            )
            SELECT id, password_hash, updated_at, created_at, updated_at
            FROM users
            """
        )
    )
    op.drop_column("users", "password_hash")

    op.create_table(
        "user_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_subject", sa.Text(), nullable=False),
        sa.Column("provider_username", sa.Text(), nullable=True),
        sa.Column("provider_email", sa.Text(), nullable=True),
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("avatar_url", sa.Text(), nullable=True),
        sa.Column(
            "profile_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "provider = lower(provider)",
            name="ck_user_identities_provider_normalized",
        ),
        sa.CheckConstraint(
            "length(provider_subject) > 0",
            name="ck_user_identities_subject_not_empty",
        ),
        sa.CheckConstraint(
            "provider_email IS NULL OR provider_email = lower(provider_email)",
            name="ck_user_identities_email_normalized",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_user_identities_provider_subject",
        ),
    )
    op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"])
    op.create_index("ix_user_identities_provider_email", "user_identities", ["provider_email"])


def downgrade() -> None:
    op.drop_index("ix_user_identities_provider_email", table_name="user_identities")
    op.drop_index("ix_user_identities_user_id", table_name="user_identities")
    op.drop_table("user_identities")

    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.execute(
        sa.text(
            """
            UPDATE users
            SET password_hash = credentials.password_hash
            FROM user_password_credentials AS credentials
            WHERE credentials.user_id = users.id
            """
        )
    )
    # This downgrade is lossless before OAuth-only registrations are enabled.
    # Once such users exist, removing the identity architecture is intentionally unsupported.
    op.alter_column("users", "password_hash", existing_type=sa.Text(), nullable=False)
    op.drop_table("user_password_credentials")

    op.drop_column("users", "last_login_at")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "display_name")
