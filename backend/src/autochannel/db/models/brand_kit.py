"""Brand kit do projeto: cores, fontes, logo e diretrizes usadas nas miniaturas (MODELO-DADOS)."""

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class BrandKit(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "brand_kits"
    __table_args__ = (UniqueConstraint("project_id", name="uq_brand_kits_project"),)

    colors: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    fonts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    logo_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    watermark_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    intro_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    outro_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    guidelines: Mapped[str] = mapped_column(Text, default="")
