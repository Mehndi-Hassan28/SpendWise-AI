"""Add users authentication and brand-tenant ownership table (M7).

Revision ID: d4e2a8b1c9f0
Revises: c585e17233a6
Create Date: 2026-12-31 02:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e2a8b1c9f0"
down_revision: str | None = "c585e17233a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create users table with role/brand consistency checks."""
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('admin', 'brand')", name=op.f("ck_users_role_valid")),
        sa.CheckConstraint(
            "(role = 'admin' AND brand_id IS NULL) "
            "OR (role = 'brand' AND brand_id IS NOT NULL)",
            name=op.f("ck_users_role_brand_consistency"),
        ),
        sa.ForeignKeyConstraint(
            ["brand_id"],
            ["brands.id"],
            name=op.f("fk_users_brand_id_brands"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.create_index("ix_users_brand_id", "users", ["brand_id"], unique=False)
    op.create_index("ix_users_role", "users", ["role"], unique=False)


def downgrade() -> None:
    """Drop users table."""
    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_brand_id", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
