"""Janela fixa e fuso do projeto na leitura do analytics (F4-T02a)."""

import uuid
from datetime import UTC, date, datetime

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.domain.timezones import local_date, safe_zone
from autochannel.pipeline.analytics_read import (
    Row,
    fallback_count,
    latest_per_publication,
    period_bounds,
    series_by_day,
)

PUB = uuid.uuid4()


def _row(window: str, views: int, captured: datetime, pub: uuid.UUID = PUB) -> Row:
    snapshot = AnalyticsSnapshot(window=window, views=views, captured_at=captured)
    return Row(pub, uuid.uuid4(), "vid", datetime(2026, 12, 1, 1, 0, tzinfo=UTC), snapshot)


def test_fixed_window_prefers_d7_over_a_newer_d28() -> None:
    d7 = _row("d7", 100, datetime(2026, 12, 9, tzinfo=UTC))
    d28 = _row("d28", 500, datetime(2026, 12, 31, tzinfo=UTC))

    assert latest_per_publication([d7, d28], "d7") == [d7]
    assert latest_per_publication([d7, d28]) == [d28]  # sem janela: o mais recente (legado)


def test_fixed_window_falls_back_to_latest_and_is_counted() -> None:
    d1 = _row("d1", 10, datetime(2026, 12, 3, tzinfo=UTC))
    other = _row("d7", 90, datetime(2026, 12, 9, tzinfo=UTC), pub=uuid.uuid4())

    rows = latest_per_publication([d1, other], "d7")

    assert fallback_count(rows, "d7") == 1


def test_period_bounds_use_the_project_timezone() -> None:
    lower, upper = period_bounds(date(2026, 12, 1), date(2026, 12, 1), "America/Sao_Paulo")

    assert lower == datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    assert upper == datetime(2026, 12, 2, 3, 0, tzinfo=UTC)


def test_series_groups_by_local_day() -> None:
    # 01:00 UTC de 1/12 ainda é 30/11 em São Paulo
    row = _row("d7", 7, datetime(2026, 12, 9, tzinfo=UTC))

    assert series_by_day([row], "views") == [(date(2026, 12, 1), 7.0)]
    assert series_by_day([row], "views", "America/Sao_Paulo") == [(date(2026, 11, 30), 7.0)]


def test_invalid_timezone_falls_back_to_sao_paulo() -> None:
    assert safe_zone("Nao/Existe").key == "America/Sao_Paulo"
    assert local_date(datetime(2026, 12, 1, 1, 0, tzinfo=UTC), "Nao/Existe") == date(2026, 11, 30)
