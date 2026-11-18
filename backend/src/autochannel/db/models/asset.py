"""Assets: arquivos de mídia deduplicados por SHA-256 dentro do projeto (MODELO-DADOS)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Asset(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_assets_project_sha256"),
        Index("ix_assets_project_kind", "project_id", "kind"),
    )

    kind: Mapped[str] = mapped_column(String(16))
    storage_backend: Mapped[str] = mapped_column(String(8), default="local")
    storage_key: Mapped[str] = mapped_column(String(512))
    mime: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    duration_s: Mapped[float | None] = mapped_column(Float, default=None)
    width: Mapped[int | None] = mapped_column(Integer, default=None)
    height: Mapped[int | None] = mapped_column(Integer, default=None)
    source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    retention: Mapped[str] = mapped_column(String(16), default="permanent")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
