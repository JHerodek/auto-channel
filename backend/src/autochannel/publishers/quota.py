"""QuotaMeter genérico (F1-T24b): cota diária por plataforma, com as regras do YouTube.

`check` é função pura: recebe o que já foi usado hoje e diz se a operação cabe. `used_today` e
`reserve` leem e gravam em `usage_records` (`metric="quota_units"`). O dia da cota é o dia do
fuso da plataforma (Pacífico, no YouTube), não o UTC.

Limitação conhecida: a soma é feita sobre a instalação inteira. Com um único cliente OAuth
global isso é exato; com clientes por projeto é conservador (conta a mais, nunca a menos).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.publication import Publication
from autochannel.db.models.usage_record import UsageRecord
from autochannel.usage.service import record_usage

METRIC = "quota_units"


CALENDAR_DAY = "calendar_day"  # zera à meia-noite do fuso da regra
ROLLING_24H = "rolling_24h"  # janela móvel: conta os usos das últimas 24 h


@dataclass(frozen=True)
class QuotaRule:
    platform: str
    daily_limit: int
    costs: dict[str, int]
    reset_tz: str
    window: str = CALENDAR_DAY


YOUTUBE = QuotaRule(
    platform="youtube",
    daily_limit=10_000,
    costs={
        "videos.insert": 1600,
        "thumbnails.set": 50,
        "comments.insert": 50,
        "comments.list": 1,
        "search.list": 100,
        "videos.list": 1,
        "channels.list": 1,
        "commentThreads.list": 1,
        "playlists.insert": 50,
        "playlistItems.insert": 50,
    },
    reset_tz="America/Los_Angeles",
)

# F5-T10: as regras das outras redes são **dados** (mesmo medidor, outra tabela).
# Valores conservadores, a reconfirmar na documentação oficial antes de cada mudança
# (SPIKE, registrado em docs/conformidade/politicas-plataformas.md). X não tem regra: o
# adaptador espera a decisão do spike F5-T08 e fica desativado até lá.
TIKTOK = QuotaRule(
    platform="tiktok",
    daily_limit=15,
    costs={"publish": 1},
    reset_tz="UTC",
    window=CALENDAR_DAY,
)
INSTAGRAM = QuotaRule(
    platform="instagram",
    daily_limit=25,
    costs={"publish": 1},
    reset_tz="UTC",
    window=ROLLING_24H,
)
FACEBOOK = QuotaRule(
    platform="facebook",
    daily_limit=10,
    costs={"publish": 1},
    reset_tz="UTC",
    window=CALENDAR_DAY,
)

# Regras por conta social (a chave é a conta, não o cliente): TikTok, Instagram e Facebook.
ACCOUNT_RULES: dict[str, QuotaRule] = {
    rule.platform: rule for rule in (TIKTOK, INSTAGRAM, FACEBOOK)
}
# Estados em que a publicação já ocupa a cota da conta (enviando ou enviada).
OCCUPYING_STATUSES = ("uploading", "uploaded", "scheduled_remote", "private_unaudited")


# Analytics tem cota própria, separada da Data API (F4-T01). A doc não fixa um custo por consulta
# (o servidor calcula), então 1 unidade por `reports.query` é a aproximação da ficha.
# TODO(F4-T01): confirmar o limite diário na Google Cloud Console e registrar a data aqui.
YOUTUBE_ANALYTICS = QuotaRule(
    platform="youtube_analytics",
    daily_limit=10_000,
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
        await consume(session, rule, operation, now=now, project_id=project_id, job_id=job_id)
    return decision


async def reserve_once(
    session: AsyncSession,
    rule: QuotaRule,
    operation: str,
    *,
    now: datetime,
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    count: int = 1,
) -> QuotaDecision:
    """Reserva `count` operações para o job, uma vez só: a retentativa não reserva de novo.

    O registro de que o job já reservou é o próprio `usage_records` (provedor, métrica e
    `job_id`): se o job já gravou as unidades de `count` operações, nada mais é gravado e a
    decisão é "permitido". Se gravou menos (reserva parcial), só o que falta é reservado.
    Quem chama faz o commit.
    """
    if operation not in rule.costs:
        raise ValueError(f"operação desconhecida para {rule.platform}: {operation}")
    unit = rule.costs[operation]
    needed = unit * count
    already = int(
        await session.scalar(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.provider == rule.platform,
                UsageRecord.metric == METRIC,
                UsageRecord.job_id == job_id,
            )
        )
        or 0
    )
    missing = needed - already
    if missing <= 0:
        return QuotaDecision(allowed=True, units=0, next_available_at=None)
    used = await used_today(session, rule, now)
    if used + missing > rule.daily_limit:
        return QuotaDecision(allowed=False, units=missing, next_available_at=next_reset(rule, now))
    await record_usage(
        session,
        project_id=project_id,
        provider=rule.platform,
        metric=METRIC,
        quantity=Decimal(missing),
        cost_usd=Decimal(0),
        job_id=job_id,
        occurred_on=local_day(now, rule),
    )
    return QuotaDecision(allowed=True, units=missing, next_available_at=None)


async def consume(
    session: AsyncSession,
    rule: QuotaRule,
    operation: str,
    *,
    now: datetime,
    project_id: uuid.UUID,
    job_id: uuid.UUID | None,
) -> None:
    """Registra uma operação que já foi feita, sem decidir nada. Quem chama faz o commit."""
    await record_usage(
        session,
        project_id=project_id,
        provider=rule.platform,
        metric=METRIC,
        quantity=Decimal(rule.costs[operation]),
        cost_usd=Decimal(0),
        job_id=job_id,
        occurred_on=local_day(now, rule),
    )


def _aware(value: datetime) -> datetime:
    """SQLite devolve datas sem fuso; o banco guarda sempre UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def check_instants(
    rule: QuotaRule, uses: Sequence[datetime], operation: str, now: datetime
) -> QuotaDecision:
    """Decide por conta, a partir dos instantes em que a conta já ocupou a cota (função pura).

    Cada uso conta uma unidade. `calendar_day`: conta os usos do dia local e, se não couber,
    devolve a próxima meia-noite. `rolling_24h`: conta os usos das últimas 24 h; se não couber,
    devolve o instante em que o uso que precisa sair da janela sai (uso + 24 h).
    """
    if operation not in rule.costs:
        raise ValueError(f"operação desconhecida para {rule.platform}: {operation}")
    units = rule.costs[operation]
    if units > rule.daily_limit:
        return QuotaDecision(allowed=False, units=units, next_available_at=None)
    snapshot = usage_snapshot(rule, uses, now)
    if rule.window == CALENDAR_DAY:
        return check(rule, snapshot.used, operation, now)
    live = _live_moments(uses, now)
    if len(live) + units <= rule.daily_limit:
        return QuotaDecision(allowed=True, units=units, next_available_at=None)
    # O uso que libera espaço é o (usados + custo - limite)-ésimo mais antigo.
    index = max(len(live) + units - rule.daily_limit - 1, 0)
    return QuotaDecision(
        allowed=False,
        units=units,
        next_available_at=live[index] + timedelta(hours=24),
    )


@dataclass(frozen=True)
class UsageSnapshot:
    """Uso da cota por conta numa janela: o que a tela e a decisão de agendar leem (F5-T22)."""

    used: int
    limit: int
    resets_at: datetime | None


def _live_moments(uses: Sequence[datetime], now: datetime) -> list[datetime]:
    """Usos que ainda contam numa janela móvel de 24 h, do mais antigo ao mais novo."""
    window_start = now - timedelta(hours=24)
    return sorted(moment for moment in (_aware(value) for value in uses) if moment > window_start)


def usage_snapshot(rule: QuotaRule, uses: Sequence[datetime], now: datetime) -> UsageSnapshot:
    """Uso e próximo reinício da cota de uma conta, a partir dos instantes de uso.

    Fonte única da regra de janela: `check_instants` (decisão) e a tela Publicações (exibição)
    leem daqui, em vez de cada uma reimplementar a contagem.
    """
    if rule.window == CALENDAR_DAY:
        today = local_day(now, rule)
        used = sum(
            1 for moment in (_aware(value) for value in uses) if local_day(moment, rule) == today
        )
        return UsageSnapshot(used, rule.daily_limit, next_reset(rule, now))
    if rule.window != ROLLING_24H:
        raise ValueError(f"janela desconhecida: {rule.window}")
    live = _live_moments(uses, now)  # o uso mais antigo que ainda conta libera a vaga em 24 h
    resets_at = live[0] + timedelta(hours=24) if live else None
    return UsageSnapshot(len(live), rule.daily_limit, resets_at)


async def account_uses(
    session: AsyncSession, account_id: uuid.UUID, exclude_publication_id: uuid.UUID
) -> list[datetime]:
    """Instantes em que a conta ocupou a cota: publicações enviando ou já enviadas.

    `quota_consumed_at` é gravado uma vez, ao iniciar o envio, e é a fonte da janela móvel, porque
    `usage_records` guarda só o dia (F5-T10). Linhas anteriores à coluna usam `updated_at`.
    A própria publicação fica de fora da contagem.
    """
    rows = await session.execute(
        select(func.coalesce(Publication.quota_consumed_at, Publication.updated_at)).where(
            Publication.social_account_id == account_id,
            Publication.id != exclude_publication_id,
            Publication.status.in_(OCCUPYING_STATUSES),
        )
    )
    return [value for (value,) in rows.all() if value is not None]
