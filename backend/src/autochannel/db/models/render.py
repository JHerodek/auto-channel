"""Render de uma produção: a timeline congelada e o estado do render (MODELO-DADOS).

`timeline_draft_id` aponta para o rascunho do editor de onde o render saiu (nulo quando o render
veio direto do roteiro). Apagar o rascunho não apaga o render: a FK vira nula.
"""

import uuid
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Render(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "renders"
    __table_args__ = (
        UniqueConstraint(
            "production_id", "variant", "version", name="uq_renders_production_version"
        ),
    )

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    variant: Mapped[str] = mapped_column(String(16), default="long_16x9")
    version: Mapped[int] = mapped_column(Integer)
    timeline_draft_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("timeline_drafts.id", ondelete="SET NULL"), default=None
    )
    timeline: Mapped[dict[str, Any]] = mapped_column(JSON)
    timeline_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    output_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("assets.id", ondelete="SET NULL"), default=None
    )
    duration_s: Mapped[float | None] = mapped_column(Float, default=None)
    backend: Mapped[str | None] = mapped_column(String(16), default=None)
    agent_id: Mapped[str | None] = mapped_column(String(64), default=None)
    render_seconds: Mapped[float | None] = mapped_column(Float, default=None)
