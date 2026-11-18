"""Templates de miniatura em camadas e as variantes geradas por produção (MODELO-DADOS)."""

import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class ThumbnailTemplate(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "thumbnail_templates"

    scope_type: Mapped[str] = mapped_column(String(16), default="global")  # global | project
    scope_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    name: Mapped[str] = mapped_column(String(80))
    layers: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Thumbnail(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "thumbnails"
    __table_args__ = (Index("ix_thumbnails_production", "production_id"),)

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    variant_index: Mapped[int] = mapped_column(Integer)  # 0..2
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("thumbnail_templates.id", ondelete="SET NULL"), default=None
    )
    text: Mapped[str] = mapped_column(Text, default="")
    base_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    layout: Mapped[str] = mapped_column(String(32), default="text_left")
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
