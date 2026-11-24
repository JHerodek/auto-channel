"""Relatórios de estratégia por projeto (MODELO-DADOS `strategy_reports`, F4-T03).

Um relatório guarda o conteúdo gerado pela IA (`content` JSON) e o modelo usado. `applied` marca
se algum item do relatório já foi aplicado ao prompt; o estado de cada item fica em `content`.
"""

from typing import Any

from sqlalchemy import JSON, Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class StrategyReport(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "strategy_reports"
    __table_args__ = (Index("ix_strategy_reports_project_kind", "project_id", "kind"),)

    # keywords | posting_times | hooks_ctas | monetization | retention_insights | compliance
    kind: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(32), default="")
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(80), default="")
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
