"""Relatório de estratégia (MODELO-DADOS, F4-T03). Um por análise; o conteúdo é JSON do job."""

from typing import Any

from sqlalchemy import JSON, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class StrategyReport(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "strategy_reports"

    # keywords | posting_times | hooks_ctas | monetization | retention_insights | compliance
    kind: Mapped[str] = mapped_column(String(32), index=True)
    period: Mapped[str] = mapped_column(String(32), default="")
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(64), default="")
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
