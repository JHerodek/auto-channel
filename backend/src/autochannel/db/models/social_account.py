"""Contas de redes sociais conectadas por projeto (MODELO-DADOS, ADR-013)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin

# Conta que não serve para chamar a plataforma: o job pede reconexão em vez de tentar.
# Critério único das coletas do YouTube (analytics, monetização e palavras-chave).
UNUSABLE_STATUSES = ("disconnected", "revoked", "needs_reconnect")


class SocialAccount(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("project_id", "platform", "external_account_id", name="uq_social_account"),
    )

    platform: Mapped[str] = mapped_column(String(16))  # youtube (F5: tiktok, meta, x)
    external_account_id: Mapped[str] = mapped_column(String(128))  # id do canal
    handle: Mapped[str] = mapped_column(String(120), default="")
    display_name: Mapped[str] = mapped_column(String(200), default="")
    # O refresh token fica cifrado no cofre; aqui só a referência.
    credential_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("credentials.id", ondelete="SET NULL"), default=None
    )
    # FK para credentials pendente na migração 0018 (ver a docstring dela).
    oauth_client_credential_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    quota: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="connected")
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
