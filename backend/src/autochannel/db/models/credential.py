"""Credenciais cifradas (MODELO-DADOS §2.2). A API nunca devolve o segredo, só `last4`."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, LargeBinary, SmallInteger, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class Credential(IdMixin, TimestampMixin, Base):
    __tablename__ = "credentials"
    __table_args__ = (Index("ix_credentials_scope_provider", "scope_type", "scope_id", "provider"),)

    scope_type: Mapped[str] = mapped_column(String(16))  # global | project
    scope_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    provider: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))  # api_key | oauth_token | oauth_client
    label: Mapped[str] = mapped_column(String(120))
    encrypted_payload: Mapped[bytes] = mapped_column(LargeBinary)
    encrypted_dek: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
    last4: Mapped[str] = mapped_column(String(4))
    scopes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
