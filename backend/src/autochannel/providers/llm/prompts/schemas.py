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
    # Limite de 100 caracteres do YouTube fica na regra de domínio (pode pedir nova tentativa).
    title: str = Field(min_length=3, max_length=300)
    description_intro: str = Field(min_length=20, max_length=1500)
    tags: list[str] = Field(max_length=15)
    hashtags: list[str] = Field(max_length=3)
    category_hint: str = Field(max_length=64)


class CaptionOut(BaseModel):
    """Legenda de uma rede sem YouTube (F5-T02). Os limites de tamanho ficam na regra de domínio."""

    caption: str = Field(min_length=10, max_length=5000)
    hashtags: list[str] = Field(max_length=30)


class ThumbnailTextOut(BaseModel):
    variants: list[str] = Field(min_length=1, max_length=3)


class CommentReplyOut(BaseModel):
    # Limite de 280 caracteres do rascunho (F3-T07b); um humano revisa antes do envio.
    reply_text: str = Field(min_length=1, max_length=280)


class InsightOut(BaseModel):
    # Achado com números vindos da curva (ex.: "Queda de 27% na cena 2"). Números fora dos dados
    # enviados são descartados pelo job (F4-T03), então o texto deve citar só o que foi recebido.
    finding: str = Field(min_length=10, max_length=300)
    evidence: list[str] = Field(min_length=1, max_length=5)
    recommendation: str = Field(min_length=5, max_length=200)
    # Texto pronto para entrar no prompt do roteiro, como uma diretriz.
    prompt_instruction: str = Field(min_length=10, max_length=300)


class InsightBatch(BaseModel):
    insights: list[InsightOut] = Field(min_length=1, max_length=5)


OUTPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "IdeaBatch": IdeaBatch,
    "ScriptOut": ScriptOut,
    "SeoOut": SeoOut,
    "CaptionOut": CaptionOut,
    "InsightBatch": InsightBatch,
    "ThumbnailTextOut": ThumbnailTextOut,
    "CommentReplyOut": CommentReplyOut,
}
