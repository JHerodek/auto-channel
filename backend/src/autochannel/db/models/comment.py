"""Comentários importados das publicações (F3-T07a; MODELO-DADOS `comments`).

`text` é guardado como texto puro: nunca é renderizado como HTML.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class Comment(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "comments"
    __table_args__ = (
        UniqueConstraint("platform", "external_id", name="uq_comments_platform_external_id"),
    )

    publication_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("publications.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(16), default="youtube")
    external_id: Mapped[str] = mapped_column(String(128))
    parent_external_id: Mapped[str | None] = mapped_column(String(128), default=None)
    author_name: Mapped[str] = mapped_column(String(200), default="")
    author_external_id: Mapped[str] = mapped_column(String(128), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    # Lista de flags: health, crisis, abuse, spam (lista vazia = sem risco).
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    # new | drafted | approved | replied | ignored | flagged
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
