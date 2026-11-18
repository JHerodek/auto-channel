"""Prompts versionados (MODELO-DADOS): globais (scope_id nulo) ou por projeto."""

import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.db.base import Base, IdMixin, TimestampMixin


class PromptTemplate(IdMixin, TimestampMixin, Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (
        UniqueConstraint(
            "scope_type", "scope_id", "kind", "name", "version", name="uq_prompt_template_version"
        ),
        Index("ix_prompt_templates_kind_scope", "kind", "scope_type", "scope_id"),
    )

    scope_type: Mapped[str] = mapped_column(String(16))  # global | project
    scope_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    kind: Mapped[str] = mapped_column(String(40))  # ideation, script_long, seo_youtube, …
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    system_prompt: Mapped[str] = mapped_column(Text)
    user_template: Mapped[str] = mapped_column(Text)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSON)  # JSON Schema da saída
    variables: Mapped[list[str]] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
