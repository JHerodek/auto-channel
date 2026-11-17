"""Estado persistido do rate limiter por `rate_key` (MODELO-DADOS §rate_buckets)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base


class RateBucket(Base):
    __tablename__ = "rate_buckets"

    rate_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tokens_minute: Mapped[float] = mapped_column(Numeric(12, 4), default=0)
    refilled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    day_resets_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    penalty_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    slow_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
