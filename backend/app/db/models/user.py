"""SQLAlchemy ORM model for authenticated SpendWise-AI users (M7)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, sql_in_clause

if TYPE_CHECKING:
    from app.db.models.brand import Brand

USER_ROLES: tuple[str, ...] = ("admin", "brand")


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Application user account with Argon2id password hash and tenant role."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(sql_in_clause("role", USER_ROLES), name="role_valid"),
        CheckConstraint(
            "(role = 'admin' AND brand_id IS NULL) "
            "OR (role = 'brand' AND brand_id IS NOT NULL)",
            name="role_brand_consistency",
        ),
        Index("ix_users_email", "email"),
        Index("ix_users_brand_id", "brand_id"),
        Index("ix_users_role", "role"),
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="brand")
    brand_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    brand: Mapped["Brand | None"] = relationship()
