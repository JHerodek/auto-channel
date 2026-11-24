"""Snapshots do YouTube Analytics por publicação (F4-T01; MODELO-DADOS `analytics_snapshots`).

Janelas fixas `d1`, `d7` e `d28` têm uma linha por publicação (upsert). A janela `daily` não
entra na unicidade: o serviço a distingue por `captured_at`.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin

FIXED_WINDOWS = ("d1", "d7", "d28")


class AnalyticsSnapshot(IdMixin, ProjectScopedMixin, Base):
    __tablename__ = "analytics_snapshots"
    __table_args__ = (
        Index(
            "ux_analytics_snapshots_publication_window",
            "publication_id",
            "window",
            unique=True,
            sqlite_where=text("window != 'daily'"),
            postgresql_where=text("window != 'daily'"),
        ),
    )

    publication_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("publications.id", ondelete="CASCADE"), index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # d1 | d7 | d28 | daily
    window: Mapped[str] = mapped_column(String(8))
    views: Mapped[int] = mapped_column(Integer, default=0)
    watch_time_min: Mapped[int] = mapped_column(Integer, default=0)
    avg_view_duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    avg_view_pct: Mapped[float] = mapped_column(Float, default=0.0)
    impressions: Mapped[int | None] = mapped_column(Integer, default=None)
    ctr: Mapped[float | None] = mapped_column(Float, default=None)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    subs_gained: Mapped[int] = mapped_column(Integer, default=0)
    # Lista de pares (razão do tempo, retenção) vinda de `elapsedVideoTimeRatio`.
    retention_curve: Mapped[list[list[float]] | None] = mapped_column(JSON, default=None)
    # Receita estimada: só F4-T10 preenche (depende do spike F4-T09). Sempre NULL aqui.
    est_revenue_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), default=None)
