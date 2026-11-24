"""Snapshot de analytics de uma publicação numa janela (MODELO-DADOS, F4-T01).

Uma linha por (publicação, janela) em `d1`/`d7`/`d28`: o upsert regrava a mesma linha em vez de
duplicar. `retention_curve` é a curva do YouTube (razão do tempo → retenção), usada na F4-T02b.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class AnalyticsSnapshot(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "analytics_snapshots"
    __table_args__ = (
        UniqueConstraint("publication_id", "window", name="uq_analytics_publication_window"),
    )

    publication_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("publications.id", ondelete="CASCADE"), index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window: Mapped[str] = mapped_column(String(8))  # d1 | d7 | d28 | daily
    views: Mapped[int] = mapped_column(Integer, default=0)
    watch_time_min: Mapped[float] = mapped_column(Float, default=0.0)
    avg_view_duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    avg_view_pct: Mapped[float] = mapped_column(Float, default=0.0)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    ctr: Mapped[float] = mapped_column(Float, default=0.0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    subs_gained: Mapped[int] = mapped_column(Integer, default=0)
    retention_curve: Mapped[list[float] | None] = mapped_column(JSON, default=None)
    est_revenue_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), default=None)
