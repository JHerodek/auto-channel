"""Metadados de publicação por plataforma (MODELO-DADOS). Editar cria uma nova versão."""

import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class SeoMetadata(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "seo_metadata"
    __table_args__ = (
        UniqueConstraint("production_id", "platform", "version", name="uq_seo_production_platform"),
    )

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16), default="youtube")
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list)
    category: Mapped[str] = mapped_column(String(64), default="")
    language: Mapped[str] = mapped_column(String(10), default="pt-BR")
    made_for_kids: Mapped[bool] = mapped_column(Boolean, default=False)
    synthetic_content: Mapped[bool] = mapped_column(Boolean, default=False)
    affiliate_block: Mapped[bool] = mapped_column(Boolean, default=False)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
