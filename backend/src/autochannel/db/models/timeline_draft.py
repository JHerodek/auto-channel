"""Rascunho editável da timeline (F3-T11a/T11b): o documento do editor e as versões do autosave.

Cada versão é imutável. `is_current` marca a versão que o editor abre. `manual_edits` guarda as
pilhas de desfazer e refazer (operações e inversas). Render congela uma cópia em `renders`.
"""

import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class TimelineDraft(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "timeline_drafts"
    __table_args__ = (
        UniqueConstraint(
            "production_id", "variant", "version", name="uq_timeline_drafts_production_version"
        ),
    )

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE")
    )
    variant: Mapped[str] = mapped_column(String(16), default="long_16x9")
    version: Mapped[int] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    manual_edits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    based_on_script_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    based_on_voiceover_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    ops_since_version: Mapped[int] = mapped_column(Integer, default=0)
    # Bloqueio otimista: sobe a cada UPDATE; duas operações concorrentes sobre a mesma linha
    # não se sobrescrevem (a segunda recebe `StaleDataError`, tratado como 409 pela API).
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": revision}  # noqa: RUF012 (padrão do SQLAlchemy)
