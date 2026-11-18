"""Aprovação de uma etapa da produção (MODELO-DADOS, F1-T26a). Guarda o que foi aprovado."""

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Approval(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "approvals"

    production_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("productions.id", ondelete="CASCADE"), index=True
    )
    # idea | script | final | publication | comment_reply
    stage: Mapped[str] = mapped_column(String(16))
    decision: Mapped[str] = mapped_column(String(24), default="approved")
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    comment: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
