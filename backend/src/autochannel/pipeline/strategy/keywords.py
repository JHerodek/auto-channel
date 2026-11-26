"""Palavras-chave e tendências (F4-T04): fontes plugáveis, ranking puro e o job `strategy.keywords`.

Fontes (`KeywordSource`): `LLMKeywordSource` (usa o `LLMProvider`, sem cota), `YouTubeSuggestSource`
(`search.list`, 100 unidades por chamada, desligada por padrão em `strategy.youtube_suggest`) e
`FakeKeywordSource` (testes). `rank` é função pura: normaliza, funde duplicatas e pontua.

O job segue as três fases do ideation: leitura curta, chamadas externas fora de transação, escrita
do relatório `kind="keywords"` depois. A cota do YouTube é conferida antes do LLM e reservada
(uma vez por job) logo antes da chamada.
"""

import re
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.idea import Idea
from autochannel.db.models.project import Project
from autochannel.db.models.social_account import UNUSABLE_STATUSES, SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.ideation import existing_titles
from autochannel.pipeline.llm_calls import guard_llm
from autochannel.providers.llm.port import LLMProvider, LLMResult
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.publishers import quota
from autochannel.publishers.youtube.comments import REQUEST_TIMEOUT
from autochannel.publishers.youtube.search import search_titles
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.publishers.youtube.upload import UploadAuth
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

REPORT_KIND = "keywords"
SEARCH_JOB = "strategy.keywords"
UPDATED_EVENT = "strategy.updated"
MIN_SEED_LENGTH = 2
MAX_SEED_LENGTH = 120
PER_SOURCE_LIMIT = 20
MAX_TERM_LENGTH = 120
POPULARITY_WEIGHT = 0.6
SOURCES_WEIGHT = 0.4
TITLE_PENALTY = 0.3
TREND_SOURCE = "trend"  # valor de `ideas.source` para ideias criadas a partir de palavras-chave

SYSTEM_PROMPT = (
    "Você sugere palavras-chave de busca para vídeos de um canal do YouTube. "
    "Responda somente com o JSON pedido."
)


@dataclass(frozen=True)
class KeywordHit:
    term: str
    source: str
    popularity: float | None  # 0..1, se a fonte informar


class KeywordSource(Protocol):
    name: str

    async def suggest(self, seed: str, *, language: str, limit: int = 20) -> list[KeywordHit]: ...


@dataclass(frozen=True)
class RankedKeyword:
    term: str
    key: str
    score: float
    sources: tuple[str, ...]
    popularity: float | None
    in_titles: bool


def normalize_term(term: str) -> str:
    """Minúsculas, sem acento e sem pontuação: `"Dormir  Melhor!"` vira `"dormir melhor"`."""
    decomposed = unicodedata.normalize("NFKD", term.lower())
    ascii_only = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_only).split())


def _clamp(value: float) -> float:
    return min(max(value, 0.0), 1.0)


@dataclass
class _Group:
    term: str
    sources: set[str] = field(default_factory=set)
    popularities: list[float] = field(default_factory=list)


def rank(hits: Sequence[KeywordHit], existing_titles: Sequence[str]) -> list[RankedKeyword]:
    """Funde termos iguais (após normalizar), pontua e ordena do melhor para o pior.

    score = 0,6 · popularidade média + 0,4 · (fontes do termo / total de fontes),
    menos 0,3 se o termo
    já aparece em algum título existente. Termo sem popularidade informada conta 0 na média.
    """
    total_sources = len({hit.source for hit in hits})
    if total_sources == 0:
        return []
    groups: dict[str, _Group] = {}
    for hit in hits:
        key = normalize_term(hit.term)
        if not key:
            continue
        group = groups.setdefault(key, _Group(term=hit.term.strip()))
        group.sources.add(hit.source)
        if hit.popularity is not None:
            group.popularities.append(_clamp(hit.popularity))
    padded_titles = [f" {normalize_term(title)} " for title in existing_titles]
    ranked: list[RankedKeyword] = []
    for key, group in groups.items():
        popularity = (
            sum(group.popularities) / len(group.popularities) if group.popularities else 0.0
        )
        score = POPULARITY_WEIGHT * popularity + SOURCES_WEIGHT * (
            len(group.sources) / total_sources
        )
        in_titles = any(f" {key} " in title for title in padded_titles)
        if in_titles:
            score -= TITLE_PENALTY
        ranked.append(
            RankedKeyword(
                term=group.term[:MAX_TERM_LENGTH],
                key=key,
                score=round(score, 4),
                sources=tuple(sorted(group.sources)),
                popularity=round(popularity, 4) if group.popularities else None,
                in_titles=in_titles,
            )
        )
    ranked.sort(key=lambda item: (-item.score, item.key))
    return ranked


def popularity_source(sources: Sequence[str], popularity: float | None) -> str | None:
    """Rótulo da origem da popularidade: o LLM só estima (não mede busca); o YouTube dá a posição
    do resultado. Termo com a IA entre as fontes é rotulado como estimativa."""
    if popularity is None:
        return None
    return "llm_estimate" if LLMKeywordSource.name in sources else "youtube_rank"


class KeywordBatchItem(BaseModel):
    term: str = Field(min_length=1, max_length=MAX_TERM_LENGTH)
    popularity: float


class KeywordBatch(BaseModel):
    keywords: list[KeywordBatchItem] = Field(default_factory=list, max_length=60)


def _user_prompt(seed: str, language: str, limit: int) -> str:
    return (
        f"Tema: {seed}\n"
        f"Idioma: {language}\n"
        f"Sugira até {limit} palavras-chave ou buscas que as pessoas digitam sobre o tema. "
        "Para cada uma, informe popularity de 0 a 1 (quanto as pessoas buscam). "
        "Termos curtos e sem repetição."
    )


class LLMKeywordSource:
    """Fonte por IA. Guarda o último `LLMResult` para o job gravar o uso de tokens."""

    name = "llm"

    def __init__(self, provider: LLMProvider, *, temperature: float = 0.7) -> None:
        self._provider = provider
        self._temperature = temperature
        self.last_result: LLMResult[KeywordBatch] | None = None

    async def suggest(self, seed: str, *, language: str, limit: int = 20) -> list[KeywordHit]:
        result = await self._provider.generate_structured(
            system=SYSTEM_PROMPT,
            user=_user_prompt(seed, language, limit),
            schema=KeywordBatch,
            temperature=self._temperature,
        )
        self.last_result = result
        return [
            KeywordHit(term=item.term.strip(), source=self.name, popularity=_clamp(item.popularity))
            for item in result.parsed.keywords[:limit]
            if item.term.strip()
        ]


class YouTubeSuggestSource:
    """Fonte pelo `search.list`: os títulos dos vídeos mais relevantes viram termos.

    Popularidade = posição no ranking do YouTube (1º = 1,0; o último fica perto de 0). A cota é
    reservada pelo job antes da chamada, não aqui.
    """

    name = "youtube"

    def __init__(self, client: httpx.AsyncClient, auth: UploadAuth) -> None:
        self._client = client
        self._auth = auth

    async def suggest(self, seed: str, *, language: str, limit: int = 20) -> list[KeywordHit]:
        titles = await search_titles(
            self._client, self._auth, query=seed, language=language, limit=limit
        )
        count = len(titles)
        return [
            KeywordHit(
                term=title[:MAX_TERM_LENGTH],
                source=self.name,
                popularity=round(1 - index / count, 4),
            )
            for index, title in enumerate(titles)
        ]


@dataclass
class FakeKeywordSource:
    """Fonte de teste: devolve sempre os mesmos acertos e registra os temas pesquisados."""

    hits: list[KeywordHit] = field(default_factory=list)
    name: str = "fake"
    calls: list[str] = field(default_factory=list)

    async def suggest(self, seed: str, *, language: str, limit: int = 20) -> list[KeywordHit]:
        self.calls.append(seed)
        return list(self.hits)


def _http_client() -> httpx.AsyncClient:
    """Cliente HTTP da fonte YouTube. Testes trocam esta função por um `MockTransport`."""
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT)


def _registry(session: AsyncSession, ctx: JobContext) -> ProviderRegistry:
    kek = ctx.kek or kek_from_env("")  # sem chave mestra, o cofre responde erro claro
    return ProviderRegistry(
        CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
    )


async def _youtube_token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
    """Token de acesso da conta. Testes trocam esta função para não tocar no cofre."""
    if ctx.kek is None:
        raise PermanentError("strategy.no_kek", "cofre de credenciais não configurado")
    try:
        return await access_token_for(session, ctx.kek, account)
    except PermanentError as error:
        if error.code == "youtube.token_revoked":
            await session.commit()  # grava a conta revogada antes do rollback (UI pede reconexão)
        raise


def _auth(ctx: JobContext, account_id: uuid.UUID, token: str) -> UploadAuth:
    async def renew() -> str:
        async with ctx.session_factory() as session:
            account = await session.get(SocialAccount, account_id)
            if account is None:
                raise PermanentError("strategy.account_unavailable", "conta do YouTube sumiu")
            fresh = await _youtube_token(session, ctx, account)
            await session.commit()
            return fresh

    return UploadAuth(token=token, renew=renew)


async def _check_search_quota(ctx: JobContext) -> None:
    """Confere (sem gravar) se cabe um `search.list`. Roda antes do LLM: sem cota, adia o job
    sem gastar a chamada de IA. Quem reserva de fato é `_reserve_search_quota`."""
    async with ctx.session_factory() as session:
        now = utcnow()
        decision = quota.check(
            quota.YOUTUBE, await quota.used_today(session, quota.YOUTUBE, now), "search.list", now
        )
    _raise_if_denied(decision)


async def _reserve_search_quota(ctx: JobContext, project_id: uuid.UUID) -> None:
    """Reserva 100 unidades (`search.list`) logo antes da chamada ao YouTube, uma vez por job:
    a retentativa (por exemplo depois de falha no YouTube) não reserva de novo."""
    async with ctx.session_factory() as session:
        decision = await quota.reserve_once(
            session,
            quota.YOUTUBE,
            "search.list",
            now=utcnow(),
            project_id=project_id,
            job_id=ctx.job_id,
        )
        await session.commit()
    _raise_if_denied(decision)


def _raise_if_denied(decision: quota.QuotaDecision) -> None:
    if decision.allowed:
        return
    if decision.next_available_at is None:  # check() sempre devolve o horário quando nega
        raise PermanentError("quota.invalid_decision", "cota negada sem horário")
    raise DeferredError("quota.exhausted", decision.next_available_at, "cota diária esgotada")


async def latest_report(session: AsyncSession, project_id: uuid.UUID) -> StrategyReport | None:
    """Relatório de palavras-chave mais recente do projeto, se houver."""
    return await session.scalar(
        select(StrategyReport)
        .where(StrategyReport.project_id == project_id, StrategyReport.kind == REPORT_KIND)
        .order_by(StrategyReport.created_at.desc())
        .limit(1)
    )


def valid_seed(raw: Any) -> str:
    """Tema sem espaços extras, entre 2 e 120 caracteres; senão erro permanente do job."""
    seed = " ".join(str(raw or "").split())
    if not MIN_SEED_LENGTH <= len(seed) <= MAX_SEED_LENGTH:
        raise PermanentError(
            "strategy.invalid_seed",
            f"o tema precisa ter entre {MIN_SEED_LENGTH} e {MAX_SEED_LENGTH} caracteres",
        )
    return seed


@job_handler(SEARCH_JOB)
async def search_keywords(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    seed = valid_seed(payload.get("seed"))

    # 1) leitura (sessão curta)
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        existing = await existing_titles(session, project_id)
        ai = await SettingsService(session).resolve_for("ai", project_id)
        strategy = await SettingsService(session).resolve_for("strategy", project_id)
        provider = await _registry(session, ctx).llm(project_id)
        youtube_enabled = bool(strategy.values.get("youtube_suggest", False))
        account: SocialAccount | None = None
        youtube_token: str | None = None
        if youtube_enabled:
            account = await session.scalar(
                select(SocialAccount).where(
                    SocialAccount.project_id == project_id,
                    SocialAccount.platform == "youtube",
                    SocialAccount.status.not_in(UNUSABLE_STATUSES),
                )
            )
            if account is not None:
                youtube_token = await _youtube_token(session, ctx, account)
        account_id = account.id if account is not None else None
        await session.commit()  # grava conta revogada ou token renovado antes das chamadas
        language = project.language
        timezone = project.timezone
        rate_key = provider_rate_key(ai.values)
        temperature = float(ai.values["temperature"])

    # 2) chamadas externas (fora de transação)
    warnings: list[str] = []
    use_youtube = youtube_enabled and account_id is not None and youtube_token is not None
    if youtube_enabled and not use_youtube:
        warnings.append("youtube.not_connected")
    if use_youtube:
        await _check_search_quota(ctx)  # só confere: adiar antes do LLM não repete a IA

    llm_source = LLMKeywordSource(provider, temperature=temperature)
    hits: list[KeywordHit] = list(
        await guard_llm(
            ctx,
            rate_key,
            llm_source.suggest(seed, language=language, limit=PER_SOURCE_LIMIT),
        )
    )
    sources_used = [llm_source.name]

    youtube_calls = 0
    if use_youtube and account_id is not None and youtube_token is not None:
        auth = _auth(ctx, account_id, youtube_token)
        await _reserve_search_quota(ctx, project_id)  # imediatamente antes da chamada
        async with _http_client() as client:
            hits.extend(
                await YouTubeSuggestSource(client, auth).suggest(
                    seed, language=language, limit=PER_SOURCE_LIMIT
                )
            )
        youtube_calls = 1
        sources_used.append(YouTubeSuggestSource.name)

    ranked = rank(hits, existing)
    used_provider = getattr(provider, "last_used", None) or provider.name
    last = llm_source.last_result

    # 3) escrita
    report_date = today_in(timezone)
    async with ctx.session_factory() as session:
        now = utcnow()
        report = StrategyReport(
            project_id=project_id,
            kind=REPORT_KIND,
            period=report_date.isoformat(),
            content={
                "seed": seed,
                "language": language,
                "sources": sources_used,
                "youtube_suggest": youtube_enabled,
                "youtube_calls": youtube_calls,
                "warnings": warnings,
                "items": [
                    {
                        "term": item.term,
                        "key": item.key,
                        "score": item.score,
                        "sources": list(item.sources),
                        "popularity": item.popularity,
                        "in_titles": item.in_titles,
                    }
                    for item in ranked
                ],
            },
            model=last.model if last is not None else "",
            applied=False,
            created_at=now,
            updated_at=now,
        )
        session.add(report)
        await session.flush()
        if last is not None:
            await record_llm_usage(
                session, project_id, used_provider, last, ctx.job_id, report_date
            )
        await session.commit()
        report_id = report.id

    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            UPDATED_EVENT,
            {"report_id": str(report_id), "count": len(ranked)},
            project_id=project_id,
        )
    return {"report_id": str(report_id), "count": len(ranked), "youtube_calls": youtube_calls}


def trend_idea(project_id: uuid.UUID, term: str) -> Idea:
    """Ideia criada a partir de uma palavra-chave (`source="trend"`)."""
    now = utcnow()
    return Idea(
        project_id=project_id,
        title=term[:200],
        angle="",
        rationale="Palavra-chave da pesquisa de tendências.",
        keywords=[term[:60]],
        source=TREND_SOURCE,
        status="new",
        created_at=now,
        updated_at=now,
    )
