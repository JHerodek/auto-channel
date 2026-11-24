"""Formas de entrada e saída da estratégia (api-conventions: snake_case)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from autochannel.pipeline.strategy.keywords import MAX_SEED_LENGTH, MIN_SEED_LENGTH


class KeywordSearchIn(BaseModel):
    seed: str = Field(min_length=MIN_SEED_LENGTH, max_length=MAX_SEED_LENGTH)


class KeywordItemOut(BaseModel):
    term: str
    score: float
    sources: list[str]
    popularity: float | None
    in_titles: bool


class KeywordReportOut(BaseModel):
    report_id: uuid.UUID | None
    seed: str
    created_at: datetime | None
    youtube_suggest: bool
    warnings: list[str]
    items: list[KeywordItemOut]


class CreateKeywordIdeaIn(BaseModel):
    term: str = Field(min_length=MIN_SEED_LENGTH, max_length=120)


class PostingSlotOut(BaseModel):
    starts_at: datetime
    local_time: str  # AAAA-MM-DDTHH:mm no fuso do projeto (valor de um datetime-local)
    weekday: int  # 0 = segunda
    hour: int
    source: str  # niche_default | own_data


class PostingTimesOut(BaseModel):
    matrix: list[list[float | None]]  # 7 x 24, intensidade 0..1; None = sem dados
    mean_views: list[list[float | None]]  # média bruta de views D+7 por célula
    counts: list[list[int]]  # posts por célula
    suggestions: list[PostingSlotOut]
    sample_size: int
    source: str
