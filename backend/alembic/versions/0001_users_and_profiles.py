"""users and candidate profiles

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320)),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "candidate_profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("full_name", sa.String(200)),
        sa.Column("contact_details", JSON, nullable=False),
        sa.Column("location", sa.String(200)),
        sa.Column("preferred_locations", JSON, nullable=False),
        sa.Column("experience_summary", sa.String(4000)),
        sa.Column("education", JSON, nullable=False),
        sa.Column("experience", JSON, nullable=False),
        sa.Column("skills", JSON, nullable=False),
        sa.Column("projects", JSON, nullable=False),
        sa.Column("certifications", JSON, nullable=False),
        sa.Column("links", JSON, nullable=False),
        sa.Column("work_authorization", JSON, nullable=False),
        sa.Column("field_sources", JSON, nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("profile_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_candidate_profiles_user_id", "candidate_profiles", ["user_id"], unique=True)
    op.create_table(
        "candidate_profile_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("profile_id", sa.Uuid(), sa.ForeignKey("candidate_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", JSON, nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("profile_id", "version"),
    )
    op.create_index("ix_candidate_profile_versions_profile_id", "candidate_profile_versions", ["profile_id"])
    op.create_index("ix_candidate_profile_versions_user_id", "candidate_profile_versions", ["user_id"])


def downgrade() -> None:
    op.drop_table("candidate_profile_versions")
    op.drop_table("candidate_profiles")
    op.drop_table("users")
