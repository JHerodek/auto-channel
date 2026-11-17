from decimal import Decimal

from sqlalchemy import Boolean, Numeric, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin


class Budget(IdMixin, ProjectScopedMixin, Base):
    """Teto de gasto. `provider` nulo = teto do projeto inteiro (MODELO-DADOS §2.5)."""

    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("project_id", "provider", "period"),)

    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    period: Mapped[str] = mapped_column(String(16), default="monthly", server_default="monthly")
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    alert_pct: Mapped[int] = mapped_column(SmallInteger, default=80, server_default="80")
    on_exceed: Mapped[str] = mapped_column(
        String(16), default="block_paid", server_default="block_paid"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
