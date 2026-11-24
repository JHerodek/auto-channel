"""QuotaMeter genérico (F1-T24b): cota diária por plataforma, com as regras do YouTube.

`check` é função pura: recebe o que já foi usado hoje e diz se a operação cabe. `used_today` e
`reserve` leem e gravam em `usage_records` (`metric="quota_units"`). O dia da cota é o dia do
fuso da plataforma (Pacífico, no YouTube), não o UTC.

Limitação conhecida: a soma é feita sobre a instalação inteira. Com um único cliente OAuth
global isso é exato; com clientes por projeto é conservador (conta a mais, nunca a menos).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.usage_record import UsageRecord
from autochannel.usage.service import record_usage

METRIC = "quota_units"


@dataclass(frozen=True)
class QuotaRule:
    platform: str
    daily_limit: int
    costs: dict[str, int]
    reset_tz: str


YOUTUBE = QuotaRule(
    platform="youtube",
    daily_limit=10_000,
    costs={
        "videos.insert": 1600,
        "thumbnails.set": 50,
        "comments.insert": 50,
        "search.list": 100,
        "videos.list": 1,
        "commentThreads.list": 1,
        "playlists.insert": 50,
        "playlistItems.insert": 50,
    },
    reset_tz="America/Los_Angeles",
)

# Cota da YouTube Analytics API, separada da Data API (F4-T01). LIMITE NÃO CONFIRMADO: a página de
# limites não informa o valor diário nem o custo de reports.query (verificado em 24/11/2026).
# Valor provisório igual ao da Data API; verificar na doc oficial antes de confiar no número.
YOUTUBE_ANALYTICS = QuotaRule(
    platform="youtube_analytics",
    daily_limit=10_000,  # limite NÃO confirmado; verificar em 24/11/2026
    costs={"reports.query": 1},
    reset_tz="America/Los_Angeles",
)


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    units: int
    next_available_at: datetime | None  # UTC; só quando não cabe


def local_day(now: datetime, rule: QuotaRule) -> date:
    """Dia da cota no fuso da plataforma. `now` precisa ser aware."""
    return now.astimezone(ZoneInfo(rule.reset_tz)).date()


def next_reset(rule: QuotaRule, now: datetime) -> datetime:
    """Próxima meia-noite do fuso da plataforma, em UTC (respeita horário de verão)."""
    zone = ZoneInfo(rule.reset_tz)
    tomorrow = local_day(now, rule) + timedelta(days=1)
    midnight = datetime.combine(tomorrow, time(0), tzinfo=zone)
    return midnight.astimezone(UTC)


def check(rule: QuotaRule, used_today: int, operation: str, now: datetime) -> QuotaDecision:
    if operation not in rule.costs:
        raise ValueError(f"operação desconhecida para {rule.platform}: {operation}")
    units = rule.costs[operation]
    if used_today + units <= rule.daily_limit:
        return QuotaDecision(allowed=True, units=units, next_available_at=None)
    return QuotaDecision(allowed=False, units=units, next_available_at=next_reset(rule, now))


async def used_today(session: AsyncSession, rule: QuotaRule, now: datetime) -> int:
    total = await session.scalar(
        select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
            UsageRecord.provider == rule.platform,
            UsageRecord.metric == METRIC,
            UsageRecord.occurred_on == local_day(now, rule),
        )
    )
    return int(total or 0)


async def reserve(
    session: AsyncSession,
    rule: QuotaRule,
    operation: str,
    *,
    now: datetime,
    project_id: uuid.UUID,
    job_id: uuid.UUID | None,
) -> QuotaDecision:
    """Decide e, se couber, registra o uso. Na mesma transação: quem chama faz o commit."""
    decision = check(rule, await used_today(session, rule, now), operation, now)
    if decision.allowed:
        await record_usage(
            session,
            project_id=project_id,
            provider=rule.platform,
            metric=METRIC,
            quantity=Decimal(decision.units),
            cost_usd=Decimal(0),
            job_id=job_id,
            occurred_on=local_day(now, rule),
        )
    return decision
