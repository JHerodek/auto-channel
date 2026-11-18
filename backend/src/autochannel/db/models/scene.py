"""Cenas de um roteiro (MODELO-DADOS). `resolved_asset_id` aponta para `assets` (F1-T11)."""

import uuid

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Scene(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "scenes"
    __table_args__ = (Index("ix_scenes_script_position", "script_id", "position"),)

    script_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("scripts.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(16))  # hook | summary | body | cta
    narration_text: Mapped[str] = mapped_column(Text)
    caption_text: Mapped[str] = mapped_column(Text, default="")
    visual_source: Mapped[str] = mapped_column(String(16), default="stock")
    visual_query_en: Mapped[str] = mapped_column(String(200), default="")
    visual_prompt: Mapped[str] = mapped_column(Text, default="")
    video_prompt: Mapped[str] = mapped_column(Text, default="")
    video_gen_provider: Mapped[str | None] = mapped_column(String(16), default=None)
    target_duration_s: Mapped[float] = mapped_column(Float)
    asset_override_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    resolved_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    # Pôster do storyboard (frame do clipe); dois cenas podem compartilhar o mesmo asset (F1-T14).
    poster_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
