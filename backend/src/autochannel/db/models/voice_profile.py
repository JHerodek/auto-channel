"""Perfil de voz do projeto (MODELO-DADOS). Um por projeto é o padrão (`is_default`)."""

from sqlalchemy import Boolean, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class VoiceProfile(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "voice_profiles"

    name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(16))  # edge | piper | fake
    voice_id: Mapped[str] = mapped_column(String(120))
    language: Mapped[str] = mapped_column(String(10), default="pt-BR")
    rate: Mapped[float] = mapped_column(Float, default=1.0)
    pitch: Mapped[float] = mapped_column(Float, default=0.0)
    style: Mapped[str] = mapped_column(String(40), default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
