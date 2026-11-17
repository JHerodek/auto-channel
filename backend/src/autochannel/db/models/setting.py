"""Configuração em camadas (MODELO-DADOS §2.2). Uma linha por (escopo, escopo_id, namespace)."""

import uuid
from typing import Any

from sqlalchemy import JSON, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class Setting(IdMixin, TimestampMixin, Base):
    __tablename__ = "settings"
    __table_args__ = (
        # Em SQLite, NULLs são distintos: a unicidade do escopo global é garantida no serviço.
        Index("ux_settings_scope_namespace", "scope_type", "scope_id", "namespace", unique=True),
    )

    scope_type: Mapped[str] = mapped_column(String(16))  # global | project | production
    scope_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)  # nulo no global
    namespace: Mapped[str] = mapped_column(String(32))
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_by: Mapped[str | None] = mapped_column(String(64), default=None)
