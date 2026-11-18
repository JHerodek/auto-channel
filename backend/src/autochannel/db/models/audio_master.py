"""Áudio mestre de uma produção: narração concatenada e mixada (MODELO-DADOS).

Criado pelo `audio.master` (F1-T16). As fronteiras medidas das cenas (`scene_boundaries`) são o que
a timeline usa para montar a grade de quadros.
"""

import uuid
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class AudioMaster(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "audio_masters"

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    variant: Mapped[str] = mapped_column(String(16), default="long_16x9")
    voiceover_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("voiceovers.id", ondelete="CASCADE")
    )
    music_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    mix_params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    scene_boundaries: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
