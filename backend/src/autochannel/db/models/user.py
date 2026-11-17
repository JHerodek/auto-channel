from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class User(IdMixin, TimestampMixin, Base):
    """Usuário local único (ADR-012). Linha única garantida pela constraint `singleton`."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("singleton", name="uq_users_singleton"),
        CheckConstraint("singleton = 1", name="singleton_true"),
    )

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sa.true(), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120))
    theme: Mapped[str] = mapped_column(String(10), default="system", server_default="system")
    locale: Mapped[str] = mapped_column(String(10), default="pt-BR", server_default="pt-BR")
    login_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa.false(), nullable=False
    )
    password_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    recovery_code_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    auto_lock_minutes: Mapped[int] = mapped_column(SmallInteger, default=30, server_default="30")
    failed_attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    tour_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    help_seen: Mapped[Any] = mapped_column(JSON, default=list)
