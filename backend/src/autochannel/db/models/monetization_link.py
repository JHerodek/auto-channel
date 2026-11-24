"""Links de afiliado do projeto (MODELO-DADOS `monetization_links`, F4-T07).

`disclosure_text` é obrigatório na API: sem aviso de afiliado o link não é aceito.
`tags` é lista JSON (portável entre SQLite e PostgreSQL).
"""

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, ProjectScopedMixin, TimestampMixin


class MonetizationLink(IdMixin, ProjectScopedMixin, TimestampMixin, Base):
    __tablename__ = "monetization_links"

    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(2048))
    network: Mapped[str] = mapped_column(String(40), default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    disclosure_text: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    clicks: Mapped[int | None] = mapped_column(Integer, default=None)
