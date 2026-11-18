"""Produções: a unidade de trabalho que vira um vídeo (MODELO-DADOS, ARQUITETURA §4.2)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Production(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "productions"
    __table_args__ = (
        Index("ix_productions_project_status", "project_id", "status"),
        Index("ix_productions_project_updated", "project_id", "updated_at"),
    )

    idea_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ideas.id", ondelete="SET NULL"), default=None
    )
    series_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("series.id", ondelete="SET NULL"), default=None
    )
    working_title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), default="IDEA")
    failed_step: Mapped[str | None] = mapped_column(String(64), default=None)
    # As FKs para scripts/thumbnails entram com as tabelas deles (F1-T06, F1-T20).
    current_script_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    selected_thumbnail_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    target_duration_s: Mapped[int | None] = mapped_column(default=None)
    formats: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["long_16x9"])
    automation_level_override: Mapped[str | None] = mapped_column(String(16), default=None)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    locked_by: Mapped[str | None] = mapped_column(String(64), default=None)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Estado para o restore; nulo fora de ARCHIVED (MODELO-DADOS §productions).
    status_before_archive: Mapped[str | None] = mapped_column(String(32), default=None)
