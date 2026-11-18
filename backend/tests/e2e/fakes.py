"""LLM fake programado por schema (F1-T29): devolve um resultado válido para cada etapa.

O `FakeLLMProvider` do app guarda respostas em fila, o que não casa com jobs que rodam em
qualquer ordem. Aqui a resposta é escolhida pelo schema pedido, então a ordem não importa.
"""

from typing import Any, TypeVar

from pydantic import BaseModel

from autochannel.providers.llm.port import LLMResult
from autochannel.providers.llm.prompts.schemas import (
    IdeaBatch,
    IdeaOut,
    SceneOut,
    ScriptOut,
    SeoOut,
    ThumbnailTextOut,
)

T = TypeVar("T", bound=BaseModel)

SCENE_WORDS = "Uma narração curta e clara que explica o assunto com calma e exemplos simples."


def _script() -> ScriptOut:
    scenes = [
        SceneOut(
            section="hook" if index == 0 else "cta" if index == 2 else "body",
            narration_text=SCENE_WORDS,
            caption_text=f"Legenda {index + 1}",
            visual_query_en="calm room at night",
            target_duration_s=8.0,
        )
        for index in range(3)
    ]
    return ScriptOut(
        hook="Você dorme bem?",
        summary="Um guia curto sobre rotina de sono.",
        cta="Inscreva-se para mais dicas.",
        disclaimer="Conteúdo informativo, sem substituir orientação profissional.",
        scenes=scenes,
    )


def _ideas() -> IdeaBatch:
    return IdeaBatch(
        ideas=[
            IdeaOut(
                title="Rotina simples para dormir melhor",
                angle="Passos pequenos e práticos",
                rationale="Tema de busca constante",
                keywords=["sono", "rotina"],
                score=0.8,
            )
        ]
    )


def _seo() -> SeoOut:
    return SeoOut(
        title="Rotina simples para dormir melhor",
        description_intro="Um guia curto com passos práticos para melhorar o sono.",
        tags=["sono", "rotina"],
        hashtags=["#sono"],
        category_hint="Saúde",
    )


def _thumbnail_texts() -> ThumbnailTextOut:
    return ThumbnailTextOut(variants=["Durma melhor", "Rotina simples", "Sono profundo"])


class ScriptedLLM:
    """Responde por schema; conta as chamadas para os testes poderem conferir o uso."""

    name = "fake"
    model = "fake-scripted"

    def __init__(self) -> None:
        self.schemas: list[str] = []

    async def generate_structured(
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[Any]:
        self.schemas.append(schema.__name__)
        builders = {
            IdeaBatch: _ideas,
            ScriptOut: _script,
            SeoOut: _seo,
            ThumbnailTextOut: _thumbnail_texts,
        }
        build = builders.get(schema)
        if build is None:
            raise AssertionError(f"schema sem resposta programada: {schema.__name__}")
        return LLMResult(parsed=build(), model=self.model, tokens_in=10, tokens_out=10)
