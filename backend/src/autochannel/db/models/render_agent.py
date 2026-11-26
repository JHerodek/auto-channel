"""Render Agent: um PC do usuário que executa `render.segment` no perfil hybrid (F6-T01a).

A instalação é única, então a tabela não tem `project_id` (é infraestrutura, não conteúdo).
O token e a chave de assinatura nunca ficam em texto: só o hash do token e a chave cifrada.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class RenderAgent(IdMixin, TimestampMixin, Base):
    __tablename__ = "render_agents"
    __table_args__ = (UniqueConstraint("name", name="ux_render_agents_name"),)

    name: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    slots: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    version: Mapped[str | None] = mapped_column(String(32), default=None)
    os_name: Mapped[str | None] = mapped_column("os", String(32), default=None)
    gpu: Mapped[str | None] = mapped_column(String(128), default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # online | offline | revoked. `online`/`offline` são recalculados por `agent_status`.
    status: Mapped[str] = mapped_column(String(16), default="offline", server_default="offline")
    # Chave HMAC do `complete`/`fail` (F6-T01b): cifrada em envelope, aad = b"agent:" + id.
    signing_key_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    signing_key_dek: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
