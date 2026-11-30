"""Palavras-chave e tendências (F4-T04): fontes plugáveis, ranking puro e o job `strategy.keywords`.

Fontes: `LLMKeywordSource` (usa o LLM do projeto, sem cota do YouTube) e `YouTubeSuggestSource`
(opt-in por configuração, cota própria). `rank` funde duplicatas, pontua e penaliza termos que já
aparecem em títulos existentes. O resultado vai para `strategy_reports` (`kind="keywords"`).
"""

import re
import unicodedata
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.llm_calls import call_llm
from autochannel.providers.llm.port import LLMProvider
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

KIND = "keywords"
YOUTUBE_SOURCE = "youtube_suggest"
LLM_SOURCE = "llm"
MAX_TERMS = 20
PENALTY_EXISTING_TITLE = 0.3
WEIGHT_POPULARITY = 0.6
WEIGHT_SOURCES = 0.4


@dataclass(frozen=True)
class KeywordHit:
    term: str
    source: str
    popularity: float | None  # 0..1, quando a fonte informa


@dataclass(frozen=True)
class RankedKeyword:
    term: str
    score: float
    sources: tuple[str, ...]
    existing_title: bool


class KeywordSource(Protocol):
    name: str

    async def suggest(
        self, seed: str, *, language: str, limit: int = MAX_TERMS
    ) -> list[KeywordHit]: ...


class LLMKeywordItem(BaseModel):
    term: str = Field(min_length=2, max_length=80)
    popularity: float = Field(ge=0, le=1)


class LLMKeywordBatch(BaseModel):
    keywords: list[LLMKeywordItem] = Field(min_length=1, max_length=MAX_TERMS)


SYSTEM_PROMPT = (
    "Você sugere palavras-chave de busca do YouTube em {language}. Responda só com JSON. "
    "Cada termo é curto, real e pesquisável. Popularidade é um número de 0 a 1 estimado."
)
USER_PROMPT = "Tema: {seed}\nSugira até {limit} termos."


def normalize(term: str) -> str:
    """Minúsculas, sem acento, espaços únicos."""
    decomposed = unicodedata.normalize("NFKD", term.casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


class LLMKeywordSource:
    name = LLM_SOURCE

    def __init__(
        self, provider: LLMProvider, *, rate_ctx: JobContext, rate_key: str, temperature: float
    ) -> None:
        self._provider = provider
        self._ctx = rate_ctx
        self._rate_key = rate_key
        self._temperature = temperature

    async def suggest(
        self, seed: str, *, language: str, limit: int = MAX_TERMS
    ) -> list[KeywordHit]:
        result = await call_llm(
            self._ctx,
            self._rate_key,
            self._provider.generate_structured(
                system=SYSTEM_PROMPT.format(language=language),
                user=USER_PROMPT.format(seed=seed, limit=limit),
                schema=LLMKeywordBatch,
                temperature=self._temperature,
            ),
        )
        return [
            KeywordHit(item.term, self.name, item.popularity)
            for item in result.parsed.keywords[:limit]
        ]


class YouTubeSuggestSource:
    """Fonte do YouTube (opt-in). `fetch` faz a chamada real e cobra a cota; testes passam um falso."""

    name = YOUTUBE_SOURCE

    def __init__(self, fetch: Callable[[str], Awaitable[list[str]]] | None) -> None:
        self._fetch = fetch

    async def suggest(
        self, seed: str, *, language: str, limit: int = MAX_TERMS
    ) -> list[KeywordHit]:
        if self._fetch is None:
            raise PermanentError(
                "strategy.youtube_not_wired",
                "a fonte do YouTube não está configurada neste ambiente",
            )
        terms = await self._fetch(seed)
        return [KeywordHit(term, self.name, None) for term in terms[:limit]]


def rank(
    hits: Sequence[KeywordHit],
    existing_titles: Sequence[str],
    *,
    total_sources: int,
) -> list[RankedKeyword]:
    """Funde duplicatas e pontua: 0,6 x popularidade média + 0,4 x (fontes / total).

    Desconta 0,3 quando o termo já aparece em algum título existente.
    """
    groups: dict[str, dict[str, Any]] = {}
    for hit in hits:
        key = normalize(hit.term)
        if not key:
            continue
        group = groups.setdefault(key, {"term": hit.term, "pops": [], "sources": set()})
        group["sources"].add(hit.source)
        if hit.popularity is not None:
            group["pops"].append(hit.popularity)
    titles = [normalize(title) for title in existing_titles]
    ranked: list[RankedKeyword] = []
    for key, group in groups.items():
        pops = group["pops"]
        popularity = sum(pops) / len(pops) if pops else 0.0
        source_share = len(group["sources"]) / total_sources if total_sources else 0.0
        score = WEIGHT_POPULARITY * popularity + WEIGHT_SOURCES * source_share
        used = any(key in title for title in titles)
        if used:
            score -= PENALTY_EXISTING_TITLE
        ranked.append(
            RankedKeyword(
                term=group["term"],
                score=round(score, 4),
                sources=tuple(sorted(group["sources"])),
                existing_title=used,
            )
        )
    return sorted(ranked, key=lambda item: item.score, reverse=True)


@job_handler("strategy.keywords")
async def search_keywords(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    seed = str(payload.get("seed", "")).strip()
    if len(seed) < 2:
        raise PermanentError(
            "strategy.seed_required", "informe um tema com pelo menos 2 caracteres"
        )
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        settings = await SettingsService(session).resolve_for("strategy", project_id)
        youtube_on = bool(settings.values.get("youtube_suggest", False))
        resolved = await SettingsService(session).resolve_for("ai", project_id)
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).llm(project_id)
        existing = list(
            await session.scalars(
                select(SeoMetadata.title).where(SeoMetadata.project_id == project_id)
            )
        )
        language = project.language
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)

    sources: list[KeywordSource] = [
        LLMKeywordSource(provider, rate_ctx=ctx, rate_key=rate_key, temperature=temperature)
    ]
    if youtube_on:
        sources.append(YouTubeSuggestSource(None))
    hits: list[KeywordHit] = []
    for source in sources:
        hits.extend(await source.suggest(seed, language=language))
    ranked = rank(hits, existing, total_sources=len(sources))

    async with ctx.session_factory() as session:
        session.add(
            StrategyReport(
                project_id=project_id,
                kind=KIND,
                period=seed[:32],
                content={
                    "seed": seed,
                    "items": [
                        {
                            "term": item.term,
                            "score": item.score,
                            "sources": list(item.sources),
                            "existing_title": item.existing_title,
                        }
                        for item in ranked
                    ],
                    "generated_at": utcnow().isoformat(),
                },
                model=str(resolved.values["model"]),
                applied=False,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.commit()
    return {"terms": len(ranked)}
