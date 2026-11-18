"""Formas de entrada e saída das produções e séries (api-conventions: snake_case, UTC)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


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


class SeriesCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    position: int = Field(default=0, ge=0)


class SeriesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    position: int
    created_at: datetime
    updated_at: datetime


class ExportOut(BaseModel):
    """Pacote de publicação manual (F1-T25): pasta e arquivos gerados."""

    path: str
    files: list[str]
