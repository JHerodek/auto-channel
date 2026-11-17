from sqlalchemy import CheckConstraint, Enum, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin
from autochannel.domain.project import ProjectStatus


class Project(IdMixin, TimestampMixin, Base):
    """Projeto = canal isolado (ver MODELO-DADOS §projects)."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("automation_level BETWEEN 0 AND 3", name="automation_level_range"),
    )

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    niche: Mapped[str | None] = mapped_column(String(120), default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    language: Mapped[str] = mapped_column(String(10), default="pt-BR", server_default="pt-BR")
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    audience: Mapped[str | None] = mapped_column(Text, default=None)
    tone_of_voice: Mapped[str | None] = mapped_column(Text, default=None)
    accent_color: Mapped[str | None] = mapped_column(String(16), default=None)
    automation_level: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(
            ProjectStatus,
            native_enum=False,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=ProjectStatus.ACTIVE,
        server_default=ProjectStatus.ACTIVE.value,
    )
