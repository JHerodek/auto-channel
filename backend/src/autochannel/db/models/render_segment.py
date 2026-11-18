"""Segmento renderizado de uma cena (MODELO-DADOS). Cache por `segment_hash`, entre versões."""

import uuid

from sqlalchemy import ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class RenderSegment(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "render_segments"

    render_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("renders.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16), default="scene")  # scene | junction (F1-T19)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("scenes.id", ondelete="SET NULL"), default=None
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    frame_count: Mapped[int] = mapped_column(Integer)
    segment_hash: Mapped[str] = mapped_column(String(64), index=True)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    status: Mapped[str] = mapped_column(String(16), default="pending")
