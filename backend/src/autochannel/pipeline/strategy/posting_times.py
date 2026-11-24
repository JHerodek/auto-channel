"""Horários de publicação (F4-T05): heatmap 7x24 e sugestão de agendamento. Funções puras.

A matriz usa a média de views em D+7 por (dia da semana, hora local do projeto). Dia 0 é segunda.
Célula sem post vira `None`, nunca zero: zero seria um dado que não existe.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

# TODO(F4-T14): explicar no manual o heatmap, a regra dos 28 dias e o padrão do nicho.
WEEKDAYS = 7
HOURS = 24
# Padrão do nicho até haver dados próprios: início das janelas 12h a 15h e 18h a 21h, dias úteis.
NICHE_HOURS = (12, 18)
NICHE_SOURCE = "niche_default"
OWN_SOURCE = "own_data"
MIN_POSTS = 8
MIN_HISTORY_DAYS = 28
MIN_CELL_POSTS = 2


@dataclass(frozen=True)
class PostPerf:
    published_at_utc: datetime
    views_d7: float


@dataclass(frozen=True)
class CellStat:
    mean_views: float
    count: int


def cell_stats(posts: list[PostPerf], tz: str) -> list[list[CellStat | None]]:
    """Média bruta de views e quantidade de posts por célula (dia da semana x hora local)."""
    zone = ZoneInfo(tz)
    sums = [[0.0] * HOURS for _ in range(WEEKDAYS)]
    counts = [[0] * HOURS for _ in range(WEEKDAYS)]
    for post in posts:
        if post.published_at_utc.tzinfo is None:
            raise ValueError("published_at_utc precisa ter fuso horário")
        local = post.published_at_utc.astimezone(zone)
        sums[local.weekday()][local.hour] += post.views_d7
        counts[local.weekday()][local.hour] += 1
    return [
        [
            CellStat(mean_views=sums[day][hour] / counts[day][hour], count=counts[day][hour])
            if counts[day][hour]
            else None
            for hour in range(HOURS)
        ]
        for day in range(WEEKDAYS)
    ]


def heat_matrix(posts: list[PostPerf], tz: str) -> list[list[float | None]]:
    """7 linhas (seg..dom) x 24 colunas (hora local). Valor = média de views em D+7, 0..1.

    Normaliza pela maior média da matriz; `None` = sem dados. Sem nenhum dado, tudo é `None`.
    """
    stats = cell_stats(posts, tz)
    peak = max((cell.mean_views for row in stats for cell in row if cell is not None), default=0.0)
    return [
        [None if cell is None else (cell.mean_views / peak if peak > 0 else 0.0) for cell in row]
        for row in stats
    ]


@dataclass(frozen=True)
class Suggestion:
    starts_at_utc: datetime
    weekday: int
    hour: int
    source: str


def has_enough_own_data(posts: list[PostPerf], now: datetime) -> bool:
    """Precisa de 8 posts e de 4 semanas de histórico (o primeiro post há 28 dias ou mais)."""
    if len(posts) < MIN_POSTS:
        return False
    first = min(post.published_at_utc for post in posts)
    return now - first >= timedelta(days=MIN_HISTORY_DAYS)


def suggest_slots(
    posts: list[PostPerf], tz: str, now: datetime, count: int = 3
) -> list[Suggestion]:
    """Próximos horários sugeridos, sempre a partir de `now`.

    Sem dados suficientes, devolve os padrões do nicho (dias úteis, 12h e 18h). Com dados, devolve
    as `count` melhores células com pelo menos 2 posts, sem repetir o mesmo dia.
    """
    if now.tzinfo is None:
        raise ValueError("now precisa ter fuso horário")
    if not has_enough_own_data(posts, now):
        return _niche_defaults(tz, now, count)
    own = _own_best_slots(posts, tz, now, count)
    return own if own else _niche_defaults(tz, now, count)


def _niche_defaults(tz: str, now: datetime, count: int) -> list[Suggestion]:
    zone = ZoneInfo(tz)
    local_today = now.astimezone(zone).date()
    slots: list[Suggestion] = []
    for offset in range(14):
        day = local_today + timedelta(days=offset)
        if day.weekday() >= 5:  # sábado e domingo ficam de fora
            continue
        for hour in NICHE_HOURS:
            starts = _local_at(day, hour, zone)
            if starts < now:
                continue
            slots.append(
                Suggestion(
                    starts_at_utc=starts,
                    weekday=day.weekday(),
                    hour=hour,
                    source=NICHE_SOURCE,
                )
            )
            if len(slots) == count:
                return slots
    return slots


def _local_at(day: date, hour: int, zone: ZoneInfo) -> datetime:
    """Instante UTC de `hour`:00 do dia local `day`."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=zone).astimezone(UTC)


def _next_occurrence(weekday: int, hour: int, tz: str, now: datetime) -> datetime:
    """Primeiro instante UTC, a partir de `now`, em que o dia da semana e a hora local batem."""
    zone = ZoneInfo(tz)
    local_now = now.astimezone(zone)
    day = local_now.date() + timedelta(days=(weekday - local_now.weekday()) % 7)
    starts = _local_at(day, hour, zone)
    if starts < now:
        starts = _local_at(day + timedelta(days=7), hour, zone)
    return starts


def _own_best_slots(posts: list[PostPerf], tz: str, now: datetime, count: int) -> list[Suggestion]:
    stats = cell_stats(posts, tz)
    ranked = sorted(
        (
            (cell.mean_views, cell.count, day, hour)
            for day, row in enumerate(stats)
            for hour, cell in enumerate(row)
            if cell is not None and cell.count >= MIN_CELL_POSTS
        ),
        key=lambda item: (-item[0], -item[1], item[2], item[3]),
    )
    slots: list[Suggestion] = []
    used_dates: set[object] = set()
    zone = ZoneInfo(tz)
    for _mean, _count, day, hour in ranked:
        starts = _next_occurrence(day, hour, tz, now)
        local_date = starts.astimezone(zone).date()
        if local_date in used_dates:
            continue
        used_dates.add(local_date)
        slots.append(Suggestion(starts_at_utc=starts, weekday=day, hour=hour, source=OWN_SOURCE))
        if len(slots) == count:
            break
    return slots
