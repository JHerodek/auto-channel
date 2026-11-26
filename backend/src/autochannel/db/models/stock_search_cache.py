"""Cache persistente das buscas de stock (MODELO-DADOS §stock_search_cache).

Tabela de infraestrutura, como `rate_buckets`: guarda respostas públicas dos bancos de mídia,
compartilhadas entre projetos, sem conteúdo nem credencial de projeto (por isso sem `project_id`).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base


class StockSearchCache(Base):
    __tablename__ = "stock_search_cache"
    __table_args__ = (Index("ix_stock_search_cache_expires_at", "expires_at"),)

    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 hex
    provider: Mapped[str] = mapped_column(String(32))
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
