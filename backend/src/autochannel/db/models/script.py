"""Roteiros versionados e imutáveis (MODELO-DADOS). Editar cria uma nova versão."""

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Script(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "scripts"
    __table_args__ = (
        UniqueConstraint(
            "production_id", "kind", "version", name="uq_scripts_production_kind_version"
        ),
        Index("ix_scripts_production", "production_id"),
    )

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16), default="long")  # long | short
    parent_script_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("scripts.id", ondelete="SET NULL"), default=None
    )
    # hook, summary, cta, disclaimer
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    guardrail_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    model: Mapped[str] = mapped_column(String(80), default="")
    prompt_template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    prompt_version: Mapped[int | None] = mapped_column(Integer, default=None)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
