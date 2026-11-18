"""Formas de entrada e saída das ideias (api-conventions: snake_case)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class IdeaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    series_id: uuid.UUID | None
    title: str
    angle: str
    rationale: str
    keywords: list[str]
    source: str
    score: Decimal | None
    status: str
    created_at: datetime
    updated_at: datetime


class GenerateIn(BaseModel):
    count: int = Field(default=5, ge=1, le=20)


class ManualIdeaIn(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    angle: str = Field(default="", max_length=500)
    rationale: str = Field(default="", max_length=2000)
    keywords: list[str] = Field(default_factory=list, max_length=8)


class JobAccepted(BaseModel):
    job_id: uuid.UUID
