"""Contas de redes sociais conectadas por projeto (ARQUITETURA §5.5, ADR-013)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class SocialAccount(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("project_id", "platform", "external_id", name="uq_social_account"),
    )

    platform: Mapped[str] = mapped_column(String(16))  # youtube (F5: tiktok, meta, x)
    external_id: Mapped[str] = mapped_column(String(128))  # id do canal
    display_name: Mapped[str] = mapped_column(String(200), default="")
    # O refresh token fica cifrado no cofre; aqui só a referência.
    credential_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("credentials.id", ondelete="SET NULL"), default=None
    )
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="connected")
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
