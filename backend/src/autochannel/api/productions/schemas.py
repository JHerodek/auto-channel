"""Formas de entrada e saída das produções e séries (api-conventions: snake_case, UTC)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from autochannel.api.productions.actions import ACTIONS
from autochannel.domain.production import ProductionStatus, can_apply


class ProductionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    idea_id: uuid.UUID | None
    series_id: uuid.UUID | None
    working_title: str
    status: str
    failed_step: str | None
    target_duration_s: int | None
    formats: list[str]
    cost_usd: Decimal
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    allowed_actions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fill_allowed_actions(self) -> "ProductionOut":
        """Ações que a UI pode oferecer agora, pela máquina de estados (nome na URL)."""
        status = ProductionStatus(self.status)
        self.allowed_actions = [name for name, event in ACTIONS.items() if can_apply(event, status)]
        return self


class SeriesCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    position: int = Field(default=0, ge=0)
    auto_playlist: bool = False


class SeriesPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    position: int | None = Field(default=None, ge=0)
    auto_playlist: bool | None = None


class SeriesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    position: int
    auto_playlist: bool = False
    # Id da playlist no YouTube (criada pelo job `publish.playlist`); a UI monta o link.
    youtube_playlist_id: str | None = None
    created_at: datetime
    updated_at: datetime


class ExportOut(BaseModel):
    """Pacote de publicação manual (F1-T25): pasta e arquivos gerados."""

    path: str
    files: list[str]
