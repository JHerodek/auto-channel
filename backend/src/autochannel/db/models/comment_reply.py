"""Resposta a um comentário: rascunho por IA, aprovação humana e envio (F3-T07b).

Uma linha por tentativa de resposta. `final_text` é o que foi aprovado (e o que é enviado);
o envio nunca usa `draft_text` sem aprovação.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class CommentReply(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "comment_replies"

    comment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("comments.id", ondelete="CASCADE"), index=True
    )
    draft_text: Mapped[str] = mapped_column(Text, default="")
    final_text: Mapped[str | None] = mapped_column(Text, default=None)
    model: Mapped[str] = mapped_column(String(64), default="")
    # draft | approved | sent | failed
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), default=None)
    external_id: Mapped[str | None] = mapped_column(String(128), default=None)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_error: Mapped[str] = mapped_column(Text, default="")
