"""Publicação de uma produção numa conta social (MODELO-DADOS, F1-T24a).

Uma linha por (produção, conta, formato). `upload_state` guarda a sessão de upload retomável
(`session_uri`, `bytes_sent`) para que uma queda no meio do envio não recomece do zero.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Publication(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint(
            "production_id",
            "social_account_id",
            "format",
            name="uq_publications_production_account",
        ),
    )

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    social_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("social_accounts.id", ondelete="CASCADE")
    )
    platform: Mapped[str] = mapped_column(String(16), default="youtube")
    format: Mapped[str] = mapped_column(String(16), default="long")
    # queued | uploading | scheduled_remote | private_unaudited | uploaded | failed
    status: Mapped[str] = mapped_column(String(24), default="queued")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Momento em que o vídeo ficou no ar: ponto de partida do analytics (F4-T01).
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Instante em que passou a ocupar a cota da conta; gravado uma vez, ao iniciar o envio (F5-T22).
    quota_consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    use_native_schedule: Mapped[bool] = mapped_column(Boolean, default=True)
    external_id: Mapped[str | None] = mapped_column(String(64), default=None)
    url: Mapped[str] = mapped_column(String(255), default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    quota_units_used: Mapped[int] = mapped_column(Integer, default=0)
    upload_state: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    # Comentários desligados no vídeo (YouTube `commentsDisabled`): não é erro, só não coleta.
    comments_disabled: Mapped[bool] = mapped_column(Boolean, default=False)
