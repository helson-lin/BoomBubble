"""Add private Creative Skill drafts and immutable published versions.

Revision ID: 016
Revises: 015
Create Date: 2026-08-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "016"
down_revision: str | None = "015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "creative_skills",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("cover_asset_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("visibility", sa.Text(), nullable=False, server_default="private"),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "draft_manifest_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'disabled', 'deleted')",
            name="ck_creative_skills_status",
        ),
        sa.CheckConstraint(
            "visibility = 'private'", name="ck_creative_skills_private_visibility"
        ),
        sa.CheckConstraint(
            "current_version >= 0", name="ck_creative_skills_current_version"
        ),
        sa.CheckConstraint("draft_revision >= 1", name="ck_creative_skills_draft_revision"),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["cover_asset_id"], ["assets.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_creative_skills_owner_user_id",
        "creative_skills",
        ["owner_user_id"],
    )
    op.create_index("ix_creative_skills_status", "creative_skills", ["status"])
    op.create_index(
        "ix_creative_skills_owner_status_updated",
        "creative_skills",
        ["owner_user_id", "status", "updated_at"],
    )
    op.create_table(
        "creative_skill_versions",
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "manifest_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_creative_skill_versions_version"),
        sa.ForeignKeyConstraint(
            ["skill_id"], ["creative_skills.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("skill_id", "version"),
    )
    op.create_index(
        "ix_creative_skill_versions_content_hash",
        "creative_skill_versions",
        ["content_hash"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_creative_skill_versions_content_hash",
        table_name="creative_skill_versions",
    )
    op.drop_table("creative_skill_versions")
    op.drop_index(
        "ix_creative_skills_owner_status_updated", table_name="creative_skills"
    )
    op.drop_index("ix_creative_skills_status", table_name="creative_skills")
    op.drop_index("ix_creative_skills_owner_user_id", table_name="creative_skills")
    op.drop_table("creative_skills")
