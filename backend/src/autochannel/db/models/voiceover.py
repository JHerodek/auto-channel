"""Narração de uma produção: áudio por cena e tempos por palavra (MODELO-DADOS).

`audio_asset_id` fica nulo até o `audio.master` (F1-T16) concatenar as cenas.
"""

import uuid
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Voiceover(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "voiceovers"

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    script_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("scripts.id", ondelete="CASCADE"))
    voice_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("voice_profiles.id", ondelete="SET NULL"), default=None
    )
    provider: Mapped[str] = mapped_column(String(16))
    audio_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    scene_audio: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    word_timings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    characters: Mapped[int] = mapped_column(Integer, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
