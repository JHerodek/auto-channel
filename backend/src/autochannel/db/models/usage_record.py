import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin


class UsageRecord(IdMixin, ProjectScopedMixin, Base):
    """Uso de provedor por dia (MODELO-DADOS §2.5). Fonte única do gasto."""

    __tablename__ = "usage_records"

    provider: Mapped[str] = mapped_column(String(32))
    metric: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
