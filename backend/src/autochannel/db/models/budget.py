from decimal import Decimal

from sqlalchemy import Boolean, Index, Numeric, SmallInteger, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin


class Budget(IdMixin, ProjectScopedMixin, Base):
    """Teto de gasto. `provider` nulo = teto do projeto inteiro (MODELO-DADOS §2.5)."""

    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("project_id", "provider", "period"),
        # Com `provider` nulo (teto do projeto inteiro) a UNIQUE acima não protege: NULLs são
        # distintos. O índice parcial garante um único teto do projeto por período.
        Index(
            "ux_budgets_project_period_no_provider",
            "project_id",
            "period",
            unique=True,
            sqlite_where=text("provider IS NULL"),
            postgresql_where=text("provider IS NULL"),
        ),
    )

    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    period: Mapped[str] = mapped_column(String(16), default="monthly", server_default="monthly")
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    alert_pct: Mapped[int] = mapped_column(SmallInteger, default=80, server_default="80")
    on_exceed: Mapped[str] = mapped_column(
        String(16), default="block_paid", server_default="block_paid"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
