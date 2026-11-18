"""Formas de saída dos prompts; o JSON Schema de cada uma vai para `output_schema`."""

from typing import Literal

from pydantic import BaseModel, Field


class IdeaOut(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    angle: str
    rationale: str
    keywords: list[str] = Field(min_length=1, max_length=8)
    score: float = Field(ge=0, le=1)


class IdeaBatch(BaseModel):
    ideas: list[IdeaOut] = Field(min_length=1, max_length=20)


class SceneOut(BaseModel):
    section: Literal["hook", "summary", "body", "cta"]
    narration_text: str = Field(min_length=10)
    caption_text: str
    visual_query_en: str = Field(min_length=3)  # busca de stock: sempre em inglês
    target_duration_s: float = Field(gt=1, le=30)


class ScriptOut(BaseModel):
    hook: str
    summary: str
    cta: str
    disclaimer: str
    scenes: list[SceneOut] = Field(min_length=3)


class SeoOut(BaseModel):
    title: str = Field(min_length=3, max_length=100)
    description: str = Field(max_length=5000)
    tags: list[str] = Field(max_length=15)


class ThumbnailTextOut(BaseModel):
    variants: list[str] = Field(min_length=1, max_length=3)


OUTPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "IdeaBatch": IdeaBatch,
    "ScriptOut": ScriptOut,
    "SeoOut": SeoOut,
    "ThumbnailTextOut": ThumbnailTextOut,
}
