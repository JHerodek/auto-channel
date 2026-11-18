"""Ideias de vídeo geradas pela IA, por tendência ou manuais (MODELO-DADOS)."""

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Idea(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "ideas"

    series_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("series.id", ondelete="SET NULL"), default=None
    )
    title: Mapped[str] = mapped_column(String(200))
    angle: Mapped[str] = mapped_column(Text, default="")
    rationale: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(16), default="ai")  # ai | trend | manual
    score: Mapped[float | None] = mapped_column(Numeric(5, 4), default=None)
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|approved|rejected|used
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
