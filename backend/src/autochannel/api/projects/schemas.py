"""Esquemas da API de projetos. Nunca expõem credenciais."""

import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from autochannel.domain.project import ProjectStatus

Name = Annotated[str, Field(min_length=1, max_length=120)]


def _check_timezone(value: str | None) -> str | None:
    """Fuso inválido quebraria o agendador e o limitador depois; recusa já na entrada."""
    if value is None:
        return value
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(
            "Fuso horário inválido (use um nome IANA, ex.: America/Sao_Paulo)"
        ) from exc
    return value


class ProjectCreate(BaseModel):
    name: Name
    slug: str | None = Field(default=None, max_length=40)
    niche: str | None = Field(default=None, max_length=120)
    description: str | None = None
    language: str = Field(default="pt-BR", max_length=10)
    timezone: str = Field(default="America/Sao_Paulo", max_length=64)
    audience: str | None = None
    tone_of_voice: str | None = None
    accent_color: str | None = Field(default=None, max_length=16)
    automation_level: int = Field(default=1, ge=0, le=3)

    _timezone = field_validator("timezone")(_check_timezone)


class ProjectUpdate(BaseModel):
    name: Name | None = None
    slug: str | None = Field(default=None, max_length=40)
    niche: str | None = Field(default=None, max_length=120)
    description: str | None = None
    language: str | None = Field(default=None, max_length=10)
    timezone: str | None = Field(default=None, max_length=64)
    audience: str | None = None
    tone_of_voice: str | None = None
    accent_color: str | None = Field(default=None, max_length=16)
    automation_level: int | None = Field(default=None, ge=0, le=3)

    _timezone = field_validator("timezone")(_check_timezone)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    niche: str | None
    description: str | None
    language: str
    timezone: str
    audience: str | None
    tone_of_voice: str | None
    accent_color: str | None
    automation_level: int
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
