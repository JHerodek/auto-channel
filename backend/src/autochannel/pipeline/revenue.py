"""Receita do YouTube (F4-T10): upsert idempotente, janela de coleta e jobs.

`upsert_entry` grava uma entrada pela chave natural `(projeto, fonte, fluxo, dia, publicação)`.
`publication_id` nulo (receita do canal) não é protegido pela UNIQUE do SQLite, então a
busca usa `IS NULL` explicitamente. `collection_range` diz quais dias buscar: os últimos 3 dias
são sempre regravados (a receita do YouTube é estimativa revisada).

`revenue.schedule` (diário) enfileira `revenue.collect` por projeto com chave do dia.
`revenue.collect` consulta o YouTube Analytics pelo rate limiter e pela cota próprios. 403
(canal fora do YPP) grava `{"monetized": false}` no relatório de monetização do dia, sem erro.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.project import Project
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.domain.timezones import local_date
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.publishers import quota
from autochannel.publishers.youtube import revenue as yt
from autochannel.publishers.youtube.analytics import AnalyticsAuth, youtube_analytics_rate_key
from autochannel.publishers.youtube.auth import REVENUE_SCOPE
from autochannel.publishers.youtube.tokens import access_token_for

SCHEDULE = "revenue.schedule"
COLLECT = "revenue.collect"
SOURCE_API = "youtube_api"
MONETIZATION_KIND = "monetization"
FIRST_WINDOW_DAYS = 90  # primeira coleta: até 90 dias para trás
REVISION_DAYS = 3  # D-3..D-1 são regravados a cada coleta
# Os dias do relatório do YouTube são do fuso do Pacífico (como a cota).
REPORT_TZ = "America/Los_Angeles"
# A consulta pede `currency=USD` explicitamente (`publishers/youtube/revenue.py`), então os valores
# chegam em USD. TODO(F4-T09): confirmar online que o relatório respeita o parâmetro para o canal.
CHANNEL_CURRENCY = "USD"
_QUANT = Decimal("0.0001")


def quantize_money(value: Decimal) -> Decimal:
    """4 casas, meio-par: a mesma precisão de `Numeric(14, 4)`, para comparar com o gravado."""
    return value.quantize(_QUANT, rounding=ROUND_HALF_EVEN)


UpsertResult = Literal["inserted", "updated", "unchanged"]

_COMPARED_FIELDS = (
    "amount",
    "currency",
    "amount_usd",
    "fx_rate",
    "is_estimated",
    "monetization_link_id",
    "platform",
    "metrics",
    "note",
)


@dataclass(frozen=True)
class RevenueEntryIn:
    project_id: uuid.UUID
    source: str
    stream: str
    occurred_on: date
    amount: Decimal
    currency: str
    is_estimated: bool
    amount_usd: Decimal | None = None
    fx_rate: Decimal | None = None
    publication_id: uuid.UUID | None = None
    monetization_link_id: uuid.UUID | None = None
    platform: str | None = None
    metrics: dict[str, Any] | None = None
    note: str = ""

    def __post_init__(self) -> None:
        # Valor com mais de 4 casas nunca seria igual ao gravado: o upsert regravaria sempre.
        object.__setattr__(self, "amount", quantize_money(self.amount))
        if self.amount_usd is not None:
            object.__setattr__(self, "amount_usd", quantize_money(self.amount_usd))


async def upsert_entry(
    session: AsyncSession, entry: RevenueEntryIn, *, now: datetime
) -> UpsertResult:
    """Insere, atualiza (se algum valor mudou) ou deixa como está. Não faz commit."""
    publication_clause = (
        RevenueEntry.publication_id.is_(None)
        if entry.publication_id is None
        else RevenueEntry.publication_id == entry.publication_id
    )
    row = await session.scalar(
        select(RevenueEntry).where(
            RevenueEntry.project_id == entry.project_id,
            RevenueEntry.source == entry.source,
            RevenueEntry.stream == entry.stream,
            RevenueEntry.occurred_on == entry.occurred_on,
            publication_clause,
        )
    )
    if row is None:
        session.add(
            RevenueEntry(
                project_id=entry.project_id,
                source=entry.source,
                stream=entry.stream,
                occurred_on=entry.occurred_on,
                publication_id=entry.publication_id,
                amount=entry.amount,
                currency=entry.currency,
                amount_usd=entry.amount_usd,
                fx_rate=entry.fx_rate,
                is_estimated=entry.is_estimated,
                monetization_link_id=entry.monetization_link_id,
                platform=entry.platform,
                metrics=entry.metrics,
                note=entry.note,
                imported_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        return "inserted"
    if all(getattr(row, field) == getattr(entry, field) for field in _COMPARED_FIELDS):
        return "unchanged"
    for field in _COMPARED_FIELDS:
        setattr(row, field, getattr(entry, field))
    row.imported_at = now
    await session.flush()
    return "updated"


def collection_range(
    now: datetime, last_collected: date | None, *, floor: date | None = None
) -> tuple[date, date] | None:
    """Dias a buscar (inclusivos). `now` deve estar no fuso dos relatórios.

    Primeira coleta: até 90 dias para trás. Depois: começa em `hoje - 3` (regrava a revisão) ou
    no dia seguinte a `last_collected`, se ele for mais antigo (preenche o buraco). Termina em
    `hoje - 1`, porque o dia corrente não está fechado. `floor` limita o início (ex.: conta nova).
    Devolve `None` quando não há dia a buscar.
    """
    today = now.date()
    end = today - timedelta(days=1)
    oldest = today - timedelta(days=FIRST_WINDOW_DAYS)
    if last_collected is None:
        start = oldest
    else:
        start = min(today - timedelta(days=REVISION_DAYS), last_collected + timedelta(days=1))
        start = max(start, oldest)
    if floor is not None:
        start = max(start, floor)
    if start > end:
        return None
    return start, end


def _has_negative_other(day: yt.DailyRevenue) -> bool:
    return day.total - day.ads - day.premium < 0


def _entries_for_day(project_id: uuid.UUID, day: yt.DailyRevenue) -> list[RevenueEntryIn]:
    """Três fluxos por dia. `other` é o resto do total, para o total não contar em dobro.

    Se anúncios + premium passam do total (arredondamento da API), `other` fica 0 e o dia é
    avisado por quem chama (`negative_other_days`); a soma gravada passa então do total.
    """
    other = max(day.total - day.ads - day.premium, Decimal("0"))
    streams = (("ads", day.ads), ("youtube_premium", day.premium), ("other", other))
    return [
        RevenueEntryIn(
            project_id=project_id,
            source=SOURCE_API,
            stream=stream,
            occurred_on=day.day,
            amount=amount,
            currency=CHANNEL_CURRENCY,
            amount_usd=amount if CHANNEL_CURRENCY == "USD" else None,
            is_estimated=True,
        )
        for stream, amount in streams
    ]


async def _write_monetized_state(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    period: date,
    monetized: bool,
) -> None:
    """Marca `monetized` no relatório de monetização do dia, preservando o resto do conteúdo."""
    async with factory() as session:
        report = await session.scalar(
            select(StrategyReport).where(
                StrategyReport.project_id == project_id,
                StrategyReport.kind == MONETIZATION_KIND,
                StrategyReport.period == period.isoformat(),
            )
        )
        if report is None:
            session.add(
                StrategyReport(
                    project_id=project_id,
                    kind=MONETIZATION_KIND,
                    period=period.isoformat(),
                    content={"monetized": monetized},
                    model="",
                    applied=False,
                )
            )
        else:
            report.content = {**(report.content or {}), "monetized": monetized}
        await session.commit()


def revenue_snapshot_key(project_id: uuid.UUID, day: date) -> str:
    return hashlib.sha256(f"revenue:{project_id}:{day.isoformat()}".encode()).hexdigest()


@job_handler(SCHEDULE)
async def schedule_revenue(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    now = utcnow()
    enqueued = 0
    async with ctx.session_factory() as session:
        accounts = (
            await session.scalars(
                select(SocialAccount)
                .where(SocialAccount.platform == "youtube", SocialAccount.status != "disconnected")
                .order_by(SocialAccount.created_at, SocialAccount.id)
            )
        ).all()
        # A coleta usa a primeira conta do projeto: o job sai com a chave dessa mesma conta.
        first_account: dict[uuid.UUID, SocialAccount] = {}
        for account in accounts:
            first_account.setdefault(account.project_id, account)
        for project_id, account in first_account.items():
            key = revenue_snapshot_key(project_id, now.date())
            existed = await session.scalar(select(Job.id).where(Job.idempotency_key == key))
            if existed is not None:
                continue
            await enqueue(
                session,
                COLLECT,
                {"project_id": str(project_id)},
                now=now,
                project_id=project_id,
                rate_key=youtube_analytics_rate_key(account.id),
                idempotency_key=key,
            )
            enqueued += 1
        await session.commit()
    return {"enqueued": enqueued}


@job_handler(COLLECT)
async def collect_revenue(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    project_id = uuid.UUID(str(payload["project_id"]))
    now = utcnow()

    # 1) leitura, janela, cota e token; a cota é reservada antes de qualquer consulta
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        account = await session.scalar(
            select(SocialAccount)
            .where(
                SocialAccount.project_id == project_id,
                SocialAccount.platform == "youtube",
                SocialAccount.status != "disconnected",
            )
            .order_by(SocialAccount.created_at, SocialAccount.id)
            .limit(1)
        )
        if account is None:
            raise PermanentError("revenue.no_channel", "conecte o canal do YouTube")
        if REVENUE_SCOPE not in (account.scopes or []):
            # Sem o monetário o Google responde 403, que seria lido como "fora do YPP".
            raise PermanentError(
                "revenue.scope_missing", "ative a receita no painel para autorizar o relatório"
            )
        if ctx.kek is None:
            raise PermanentError("revenue.no_kek", "cofre de credenciais não configurado")
        last = await session.scalar(
            select(func.max(RevenueEntry.occurred_on)).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.source == SOURCE_API,
            )
        )
        report_now = now.astimezone(ZoneInfo(REPORT_TZ))
        window = collection_range(report_now, last)
        if window is None:
            return {"skipped": "nenhum dia a coletar"}
        try:
            token = await access_token_for(session, ctx.kek, account)
        except PermanentError as error:
            if error.code == "youtube.token_revoked":
                await session.commit()  # grava a conta revogada e a purga antes do rollback
            raise
        decision = await quota.reserve(
            session,
            quota.YOUTUBE_ANALYTICS,
            "reports.query",
            now=now,
            project_id=project_id,
            job_id=ctx.job_id,
        )
        if not decision.allowed:
            await session.rollback()
            if decision.next_available_at is None:
                raise PermanentError("quota.invalid_decision", "cota negada sem horário")
            raise DeferredError(
                "revenue.quota_exceeded",
                decision.next_available_at,
                "cota diária do Analytics esgotada",
            )
        await session.commit()
        period = local_date(now, project.timezone)

    # 2) rede, fora de qualquer sessão de banco
    start, end = window
    result = await yt.fetch_daily_revenue(AnalyticsAuth(token=token, renew=None), start, end)

    # 3) não monetizado: estado normal, não é erro nem retry
    if isinstance(result, yt.NotMonetized):
        await _write_monetized_state(ctx.session_factory, project_id, period, monetized=False)
        _publish(ctx, project_id, start, end, monetized=False)
        return {"monetized": False}

    # 4) gravação por upsert na chave natural
    counts: dict[str, int] = {"inserted": 0, "updated": 0, "unchanged": 0}
    async with ctx.session_factory() as session:
        for day in result:
            for entry in _entries_for_day(project_id, day):
                counts[await upsert_entry(session, entry, now=now)] += 1
        zeroed = await _zero_missing_days(session, project_id, start, end, result, now=now)
        await session.commit()
    await _write_monetized_state(ctx.session_factory, project_id, period, monetized=True)
    _publish(ctx, project_id, start, end, monetized=True)
    negative = [day.day.isoformat() for day in result if _has_negative_other(day)]
    return {
        "monetized": True,
        "days": len(result),
        "zeroed": zeroed,
        "negative_other_days": negative,
        **counts,
    }


async def _zero_missing_days(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
    result: list[yt.DailyRevenue],
    *,
    now: datetime,
) -> int:
    """Zera as linhas `youtube_api` de dias da janela que a API não devolveu.

    A API omite o dia quando a receita foi revisada para zero; sem isso a linha antiga ficaria
    valendo. Só zera linhas que já existem (não cria linha nova para dia sem dado).
    """
    returned = {day.day for day in result}
    rows = (
        await session.scalars(
            select(RevenueEntry).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.source == SOURCE_API,
                RevenueEntry.publication_id.is_(None),
                RevenueEntry.occurred_on >= start,
                RevenueEntry.occurred_on <= end,
            )
        )
    ).all()
    zeroed = 0
    for row in rows:
        if row.occurred_on in returned or (row.amount == 0 and row.amount_usd == 0):
            continue
        entry = RevenueEntryIn(
            project_id=project_id,
            source=SOURCE_API,
            stream=row.stream,
            occurred_on=row.occurred_on,
            amount=Decimal("0"),
            currency=row.currency,
            amount_usd=Decimal("0") if row.amount_usd is not None else None,
            is_estimated=True,
        )
        if await upsert_entry(session, entry, now=now) == "updated":
            zeroed += 1
    return zeroed


def _publish(
    ctx: JobContext, project_id: uuid.UUID, start: date, end: date, *, monetized: bool
) -> None:
    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            "revenue.updated",
            {"start": start.isoformat(), "end": end.isoformat(), "monetized": monetized},
            project_id=project_id,
        )
