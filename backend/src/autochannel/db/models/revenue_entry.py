"""Entrada de receita do projeto (MODELO-DADOS `revenue_entries`, F4-T10).

Valores monetários são `Numeric` (nunca `float`). `publication_id` nulo é a receita do canal;
como em SQLite valores nulos são distintos na UNIQUE, a unicidade desse caso é garantida pelo
serviço (`pipeline/revenue.py`, consulta com `IS NULL`). `amount_usd` fica nulo quando a moeda
não é USD e não há taxa informada.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class RevenueEntry(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "revenue_entries"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source",
            "stream",
            "occurred_on",
            "publication_id",
            name="uq_revenue_entries_natural_key",
        ),
        Index("ix_revenue_entries_project_occurred", "project_id", "occurred_on"),
    )

    # youtube_api | studio_csv | manual
    source: Mapped[str] = mapped_column(String(20))
    # ads | youtube_premium | memberships | super_chat | affiliate | sponsorship
    # | digital_product | other
    stream: Mapped[str] = mapped_column(String(32))
    platform: Mapped[str | None] = mapped_column(String(20), default=None)
    publication_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("publications.id", ondelete="CASCADE"), index=True, default=None
    )
    monetization_link_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("monetization_links.id", ondelete="SET NULL"), default=None
    )
    occurred_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    currency: Mapped[str] = mapped_column(String(3))
    amount_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), default=None)
    fx_rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), default=None)
    is_estimated: Mapped[bool] = mapped_column(Boolean, default=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    note: Mapped[str] = mapped_column(Text, default="")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
