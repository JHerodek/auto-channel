"""Fluxo OAuth pendente: `state` de uso único com o verifier do PKCE e validade curta."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, ProjectScopedMixin


class OAuthState(ProjectScopedMixin, Base):
    __tablename__ = "oauth_states"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(16))
    code_verifier: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Dados do pedido que a troca do código precisa e o retorno não traz (ex.: Instagram: o tipo de
    # login escolhido no início). Nunca guarda segredo.
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
