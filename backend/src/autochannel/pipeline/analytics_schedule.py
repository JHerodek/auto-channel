"""Agenda das janelas do YouTube Analytics (F4-T01): função pura, sem I/O.

Regra: a janela de N dias termina no fim do dia `date(published_at) + N` (UTC). A coleta fica
devida a partir de 00:00 UTC do dia seguinte a esse fim, somado `lag_days` (padrão 0, decisão do
coordenador: o atraso de ~48 h do YouTube fica coberto por essa regra; `lag_days` continua
disponível para ajuste). Exemplo: publicado em 01/12/2026 → d1 devida em 03/12 00:00 UTC,
d7 em 09/12 00:00 UTC, d28 em 30/12 00:00 UTC.
"""

from datetime import UTC, date, datetime, time, timedelta

WINDOWS: dict[str, int] = {"d1": 1, "d7": 7, "d28": 28}


def due_at(published_day: date, days: int, lag_days: int = 0) -> datetime:
    """Instante (UTC) a partir do qual a janela de `days` dias é coletável."""
    start = datetime.combine(published_day + timedelta(days=days + 1), time(0), tzinfo=UTC)
    return start + timedelta(days=lag_days)


def due_windows(
    published_at: datetime | None,
    collected: set[str],
    now: datetime,
    lag_days: int = 0,
) -> list[str]:
    """Janelas já devidas e ainda não coletadas, na ordem d1, d7, d28.

    `published_at` precisa ser aware. Sem data de publicação, não há janela: devolve [].
    """
    if published_at is None:
        return []
    published_day = published_at.astimezone(UTC).date()
    return [
        window
        for window, days in WINDOWS.items()
        if window not in collected and now >= due_at(published_day, days, lag_days)
    ]
