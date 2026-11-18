"""Formas de saída dos prompts; o JSON Schema de cada uma vai para `output_schema`."""

from pydantic import BaseModel, Field


class IdeaOut(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    angle: str
    rationale: str
    keywords: list[str] = Field(min_length=1, max_length=8)
    score: float = Field(ge=0, le=1)


class IdeaBatch(BaseModel):
    ideas: list[IdeaOut] = Field(min_length=1, max_length=20)


class Scene(BaseModel):
    narration_text: str = Field(min_length=1)
    visual_query_en: str = Field(min_length=3)  # busca de stock: sempre em inglês


class ScriptOut(BaseModel):
    title: str = Field(min_length=3, max_length=100)
    hook: str  # primeiros 15 s
    scenes: list[Scene] = Field(min_length=3)
    cta: str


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
