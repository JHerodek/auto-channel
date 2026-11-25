"""Fuso do projeto: nunca quebra por nome inválido (cai no fuso padrão do produto)."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "America/Sao_Paulo"


def safe_zone(name: str | None) -> ZoneInfo:
    """`ZoneInfo` do nome; nome inválido ou vazio usa `America/Sao_Paulo`."""
    try:
        return ZoneInfo(name or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_date(moment: datetime, name: str | None) -> date:
    """Dia do instante no fuso `name`. Instante sem fuso é tratado como UTC (SQLite)."""
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
    return aware.astimezone(safe_zone(name)).date()
