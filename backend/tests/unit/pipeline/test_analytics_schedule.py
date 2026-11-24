from datetime import UTC, datetime

import pytest

from autochannel.pipeline.analytics_schedule import due_at, due_windows

PUBLISHED = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("published_at", "collected", "now", "expected"),
    [
        # d7 devida em 09/12 00:00 UTC: já passou às 10:00 do dia 9.
        (PUBLISHED, {"d1"}, datetime(2026, 12, 9, 10, 0, tzinfo=UTC), ["d7"]),
        # d28 devida em 30/12 00:00 UTC.
        (PUBLISHED, {"d1"}, datetime(2026, 12, 30, 10, 0, tzinfo=UTC), ["d7", "d28"]),
        # Antes da primeira janela (d1 devida em 03/12 00:00 UTC).
        (PUBLISHED, set(), datetime(2026, 12, 2, 23, 59, tzinfo=UTC), []),
        # Exatamente no instante devido conta como devido.
        (PUBLISHED, set(), datetime(2026, 12, 3, 0, 0, tzinfo=UTC), ["d1"]),
        # Tudo já coletado.
        (PUBLISHED, {"d1", "d7", "d28"}, datetime(2027, 1, 5, tzinfo=UTC), []),
        # Sem publicação: nada a coletar.
        (None, set(), datetime(2027, 1, 5, tzinfo=UTC), []),
    ],
)
def test_due_windows_table(
    published_at: datetime | None,
    collected: set[str],
    now: datetime,
    expected: list[str],
) -> None:
    assert due_windows(published_at, collected, now) == expected


def test_lag_days_pushes_every_window_later() -> None:
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert due_windows(PUBLISHED, {"d1"}, now, lag_days=2) == []
    assert due_windows(PUBLISHED, {"d1"}, datetime(2026, 12, 11, 0, 0, tzinfo=UTC), lag_days=2) == [
        "d7"
    ]


def test_due_at_uses_the_utc_day_of_publication() -> None:
    # Publicado às 23:30 de 01/12 em São Paulo (02/12 02:30 UTC): o dia UTC é 02/12.
    late_evening = datetime(2026, 12, 2, 2, 30, tzinfo=UTC)
    assert due_windows(late_evening, set(), datetime(2026, 12, 3, 0, 0, tzinfo=UTC)) == []
    assert due_windows(late_evening, set(), datetime(2026, 12, 4, 0, 0, tzinfo=UTC)) == ["d1"]
    assert due_at(late_evening.date(), 1) == datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
