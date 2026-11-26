"""Formas de entrada e saída da estratégia (api-conventions: snake_case)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from autochannel.pipeline.strategy.hooks import HookType
from autochannel.pipeline.strategy.keywords import MAX_SEED_LENGTH, MIN_SEED_LENGTH


class KeywordSearchIn(BaseModel):
    seed: str = Field(min_length=MIN_SEED_LENGTH, max_length=MAX_SEED_LENGTH)


class KeywordItemOut(BaseModel):
    term: str
    score: float
    sources: list[str]
    popularity: float | None
    # De onde vem `popularity`: estimativa do LLM ("llm_estimate": não é volume de busca medido)
    # ou posição no ranking do YouTube ("youtube_rank"). None quando não há popularidade.
    popularity_source: str | None = None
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


class HookTypeOut(BaseModel):
    hook_type: HookType
    sample_size: int  # ganchos do tipo (n)
    enough_data: bool  # n >= MIN_SAMPLES
    mean_avg_view_pct: float | None  # fração 0..1; None = poucos dados
    mean_retention_15s: float | None  # None = poucos dados ou sem curva


class HookExampleOut(BaseModel):
    text: str
    hook_type: HookType
    avg_view_pct: float


class HooksOut(BaseModel):
    min_samples: int
    sample_size: int
    types: list[HookTypeOut]
    examples: list[HookExampleOut]


class ApplyHookDirectiveIn(BaseModel):
    hook_type: HookType


class HookDirectiveOut(BaseModel):
    template_id: uuid.UUID
    version: int
