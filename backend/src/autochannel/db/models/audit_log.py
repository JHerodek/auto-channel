import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, utcnow


class AuditLog(IdMixin, Base):
    """Trilha de auditoria (MODELO-DADOS §2.5). Sem FK para `projects`: o log da exclusão
    do projeto precisa sobreviver a ele."""

    __tablename__ = "audit_logs"

    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str | None] = mapped_column(String(64), default=None)
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None, index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64), default=None)
    before: Mapped[Any | None] = mapped_column(JSON, default=None)
    after: Mapped[Any | None] = mapped_column(JSON, default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
