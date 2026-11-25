"""Agentes de render (MODELO-DADOS §2, ARQUITETURA §4.5). Existem só no perfil `hybrid` (F6)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class RenderAgent(IdMixin, TimestampMixin, Base):
    __tablename__ = "render_agents"

    name: Mapped[str] = mapped_column(String(64), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64))  # sha256 do token `acag_…` (nunca o token)
    capabilities: Mapped[list[Any]] = mapped_column(JSON, default=list)
    slots: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    version: Mapped[str | None] = mapped_column(String(32), default=None)
    os: Mapped[str | None] = mapped_column(String(16), default=None)
    gpu: Mapped[str | None] = mapped_column(String(64), default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    status: Mapped[str] = mapped_column(String(16), default="offline", server_default="offline")
    # Chave HMAC de `complete`/`fail` (F6-T01b), cifrada em envelope. Nula até o T01b.
    signing_key_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    signing_key_dek: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
