"""Fila de jobs no SQLite (MODELO-DADOS §jobs, ARQUITETURA §4.3)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class Job(IdMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index(
            "ix_jobs_queue",
            "required_capability",
            "priority",
            "created_at",
            sqlite_where=text("status = 'queued'"),
        ),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True, default=None
    )
    # Sem FK até a F1 (a tabela `productions` ainda não existe).
    production_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    priority: Mapped[int] = mapped_column(SmallInteger, default=100, server_default="100")
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    rate_key: Mapped[str | None] = mapped_column(String(128), default=None)
    required_capability: Mapped[str] = mapped_column(String(16), default="io", server_default="io")
    lease_owner: Mapped[str | None] = mapped_column(String(64), default=None)
    # Quem executou por último (`inline:…`, `agent:…`, `lambda:…`). Ao contrário de `lease_owner`,
    # não é zerado ao concluir, então a tela da Fila filtra por backend também os jobs terminados.
    worker_id: Mapped[str | None] = mapped_column(String(64), default=None)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    progress: Mapped[float | None] = mapped_column(Numeric(5, 4), default=None)
    progress_message: Mapped[str | None] = mapped_column(String(255), default=None)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, default=None)
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="SET NULL"), default=None
    )
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
