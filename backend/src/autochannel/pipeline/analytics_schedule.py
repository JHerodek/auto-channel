"""Agenda das janelas de analytics (F4-T01): função pura, sem banco nem relógio.

Cada janela (`d1`, `d7`, `d28`) fecha N dias depois da publicação e só vale a partir das 00:00 UTC
do dia seguinte a esse fechamento. Quem chama passa `now` (testes passam uma data fixa).
"""

from datetime import UTC, datetime, timedelta

WINDOWS: dict[str, int] = {"d1": 1, "d7": 7, "d28": 28}


def as_utc(value: datetime) -> datetime:
    """SQLite devolve datas sem fuso: sem `tzinfo`, o valor é UTC (como é gravado)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def due_windows(
    published_at: datetime | None,
    collected: set[str],
    now: datetime,
    *,
    lag_days: int = 0,
) -> list[str]:
    """Janelas já vencidas e ainda não coletadas, na ordem `d1`, `d7`, `d28`.

    `lag_days` atrasa o vencimento (para dar tempo ao YouTube de fechar os dados). O padrão é 0,
    porque os exemplos da ficha F4-T01 valem sem atraso; ver a pergunta na Etapa de revisão.
    """
    if published_at is None:
        return []
    start = as_utc(published_at)
    due: list[str] = []
    for window, days in WINDOWS.items():
        if window in collected:
            continue
        window_end = datetime.combine(
            (start + timedelta(days=days)).date() + timedelta(days=1),
            datetime.min.time(),
            tzinfo=UTC,
        )
        if now >= window_end + timedelta(days=lag_days):
            due.append(window)
    return due
