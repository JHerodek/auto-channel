"""Rate limiter por `rate_key`: token bucket por minuto, cota diária (RPD) e penalidade em 429.

O algoritmo (`try_acquire`) é puro e recebe o relógio. `RateLimiter` persiste o estado em
`rate_buckets` e roda dentro da transação de quem reserva (ver jobs/queue.py).
Todos os datetimes são UTC-aware na entrada; o SQLite devolve naive, lidos como UTC.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.rate_bucket import RateBucket

SLOW_AFTER_PENALTY_SECONDS = 600  # após um 429, o rpm efetivo cai à metade por 10 min


@dataclass(frozen=True)
class Limits:
    rpm: int | None = None
    rpd: int | None = None
    concurrency: int | None = None
    # O dia da cota do free tier do Gemini vira à meia-noite do Pacífico.
    reset_tz: str = "America/Los_Angeles"


@dataclass
class BucketState:
    tokens: float
    refilled_at: datetime
    day_used: int
    day_resets_at: datetime
    penalty_until: datetime | None = None
    slow_until: datetime | None = None


@dataclass(frozen=True)
class Decision:
    allowed: bool
    wait_seconds: float = 0.0
    reason: str | None = None  # "rpm" | "rpd" | "penalty"


def next_midnight(now: datetime, tz_name: str) -> datetime:
    """Próxima meia-noite local (no fuso `tz_name`), devolvida em UTC."""
    local = now.astimezone(ZoneInfo(tz_name))
    following_day = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return following_day.astimezone(UTC)


def try_acquire(state: BucketState, limits: Limits, now: datetime) -> Decision:
    """Tenta consumir uma ficha. Muta `state` apenas quando permite."""
    if state.penalty_until is not None and now < state.penalty_until:
        return Decision(False, (state.penalty_until - now).total_seconds(), "penalty")

    if now >= state.day_resets_at:
        state.day_used = 0
        state.day_resets_at = next_midnight(now, limits.reset_tz)

    if limits.rpd is not None and state.day_used >= limits.rpd:
        return Decision(False, (state.day_resets_at - now).total_seconds(), "rpd")

    if limits.rpm is None:
        state.day_used += 1
        state.refilled_at = now
        return Decision(True)

    slow = state.slow_until is not None and now < state.slow_until
    rpm = limits.rpm / 2 if slow else float(limits.rpm)
    elapsed = max(0.0, (now - state.refilled_at).total_seconds())
    state.tokens = min(rpm, state.tokens + elapsed * rpm / 60)
    state.refilled_at = now

    if state.tokens >= 1:
        state.tokens -= 1
        state.day_used += 1
        return Decision(True)
    return Decision(False, (1 - state.tokens) * 60 / rpm, "rpm")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def current_tokens(row: RateBucket, now: datetime) -> float:
    """Fichas disponíveis agora (o saldo gravado mais o reabastecimento desde `refilled_at`)."""
    stored = float(row.tokens_minute or 0)
    rpm = (row.limits or {}).get("rpm")
    if rpm is None:
        return stored
    slow = row.slow_until is not None and now < _aware(row.slow_until)
    effective = float(rpm) / 2 if slow else float(rpm)
    elapsed = max(0.0, (now - _aware(row.refilled_at)).total_seconds())
    return min(effective, stored + elapsed * effective / 60)


def current_day_used(row: RateBucket, now: datetime) -> int:
    """Uso do dia, zerado se a virada do dia da cota já passou."""
    return 0 if now >= _aware(row.day_resets_at) else row.day_used


class RateLimiter:
    async def _get_or_create(
        self, session: AsyncSession, rate_key: str, now: datetime, limits: Limits
    ) -> RateBucket:
        """Bucket novo começa cheio (rpm fichas) e com o dia zerado no fuso do limite."""
        row = await session.get(RateBucket, rate_key)
        if row is None:
            row = RateBucket(
                rate_key=rate_key,
                limits={},
                tokens_minute=float(limits.rpm or 0),
                refilled_at=now,
                day_used=0,
                day_resets_at=next_midnight(now, limits.reset_tz),
            )
            session.add(row)
        return row

    async def acquire(
        self, session: AsyncSession, rate_key: str, limits: Limits, *, now: datetime
    ) -> Decision:
        row = await self._get_or_create(session, rate_key, now, limits)
        state = BucketState(
            tokens=float(row.tokens_minute or 0),
            refilled_at=_aware(row.refilled_at),
            day_used=row.day_used,
            day_resets_at=_aware(row.day_resets_at),
            penalty_until=_aware(row.penalty_until) if row.penalty_until else None,
            slow_until=_aware(row.slow_until) if row.slow_until else None,
        )
        decision = try_acquire(state, limits, now)
        # Guarda os limites usados, para a tela da Fila mostrar rpm/rpd sem consultar a config.
        row.limits = {k: v for k, v in asdict(limits).items() if v is not None}
        row.tokens_minute = state.tokens
        row.refilled_at = state.refilled_at
        row.day_used = state.day_used
        row.day_resets_at = state.day_resets_at
        await session.flush()
        return decision

    async def on_rate_limited(
        self, session: AsyncSession, rate_key: str, retry_after_seconds: float, *, now: datetime
    ) -> None:
        """Um 429 do provedor: espera `retry_after` e reduz o rpm pela metade por 10 min depois."""
        row = await self._get_or_create(session, rate_key, now, Limits())
        penalty_until = now + timedelta(seconds=retry_after_seconds)
        row.penalty_until = penalty_until
        row.slow_until = penalty_until + timedelta(seconds=SLOW_AFTER_PENALTY_SECONDS)
        await session.flush()


LIMITS: dict[
    str, Limits
] = {}  # por prefixo do rate_key (antes do ':'); preenchido pelas configurações


def get_limits(rate_key: str) -> Limits:
    return LIMITS.get(rate_key.split(":", 1)[0], Limits())
