"""Formas de entrada e saída da monetização (F4-T07; api-conventions: snake_case)."""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

Tag = Annotated[str, Field(max_length=40)]


def _checked_url(value: str) -> str:
    cleaned = value.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("a URL deve começar com https://")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("a URL não pode conter usuário ou senha")
    return cleaned


def clean_network(value: str) -> str:
    return value.strip()


def clean_tags(values: list[str]) -> list[str]:
    """Tags sem espaços nas pontas e sem vazias (mesma regra no POST e no PATCH)."""
    return [tag.strip() for tag in values if tag.strip()]


def _checked_text(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("campo obrigatório")
    return cleaned


class LinkIn(BaseModel):
    """Link de afiliado. `disclosure_text` é obrigatório: sem aviso, a API responde 422."""

    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)
    network: str = Field(default="", max_length=40)
    tags: list[Tag] = Field(default_factory=list, max_length=20)
    disclosure_text: str = Field(min_length=1, max_length=2000)
    is_active: bool = True

    @field_validator("name", "disclosure_text")
    @classmethod
    def _text(cls, value: str) -> str:
        return _checked_text(value)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        return _checked_url(value)


class LinkPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    network: str | None = Field(default=None, max_length=40)
    tags: list[Tag] | None = Field(default=None, max_length=20)
    disclosure_text: str | None = Field(default=None, min_length=1, max_length=2000)
    is_active: bool | None = None

    @field_validator("name", "disclosure_text")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return None if value is None else _checked_text(value)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else _checked_url(value)


class LinkOut(BaseModel):
    id: uuid.UUID
    name: str
    url: str
    network: str
    tags: list[str]
    disclosure_text: str
    is_active: bool
    clicks: int | None
    created_at: datetime


class ThresholdsOut(BaseModel):
    subscribers: int
    watch_hours_12m: int
    shorts_views_90d: int
    verified_on: str
    verification_status: str


class ProgressOut(BaseModel):
    pct_subscribers: float | None  # None: canal com inscritos ocultos (não é zero)
    subscribers_hidden: bool = False
    pct_hours: float
    pct_shorts: float | None  # None: visualizações de Shorts não coletadas nesta versão
    eligible_long: bool
    eligible_shorts: bool | None
    eta_days: int | None


class MonetizationOut(BaseModel):
    thresholds: ThresholdsOut
    collected_on: str | None
    subscribers: int | None
    watch_hours_12m: float | None
    estimate_notice: str
    progress: ProgressOut | None
    plan: str
    links: list[LinkOut]
