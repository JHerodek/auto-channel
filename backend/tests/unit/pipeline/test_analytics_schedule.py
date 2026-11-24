"""Agenda das janelas de analytics (F4-T01): função pura, datas fixas."""

from datetime import UTC, datetime

import pytest

from autochannel.pipeline.analytics_schedule import due_windows

PUBLISHED = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("collected", "now", "expected"),
    [
        # d1 vence em 03/12 00:00; d7 em 09/12 00:00; d28 em 30/12 00:00
        (set(), datetime(2026, 12, 2, 10, 0, tzinfo=UTC), []),
        (set(), datetime(2026, 12, 3, 0, 0, tzinfo=UTC), ["d1"]),
        (set(), datetime(2026, 12, 9, 10, 0, tzinfo=UTC), ["d1", "d7"]),
        ({"d1"}, datetime(2026, 12, 9, 10, 0, tzinfo=UTC), ["d7"]),
        ({"d1"}, datetime(2026, 12, 30, 10, 0, tzinfo=UTC), ["d7", "d28"]),
        ({"d1", "d7", "d28"}, datetime(2027, 1, 30, 0, 0, tzinfo=UTC), []),
    ],
)
def test_due_windows_table(collected: set[str], now: datetime, expected: list[str]) -> None:
    assert due_windows(PUBLISHED, collected, now) == expected


def test_unpublished_video_has_no_windows() -> None:
    assert due_windows(None, set(), datetime(2030, 1, 1, tzinfo=UTC)) == []


def test_lag_postpones_the_window() -> None:
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert due_windows(PUBLISHED, {"d1"}, now, lag_days=2) == []
    assert due_windows(PUBLISHED, {"d1"}, datetime(2026, 12, 11, 0, 0, tzinfo=UTC), lag_days=2) == [
        "d7"
    ]


def test_late_evening_publication_counts_from_its_utc_day() -> None:
    # 23:30 UTC de 01/12: a janela d1 fecha em 02/12 e vale a partir de 03/12 00:00 UTC.
    published = datetime(2026, 12, 1, 23, 30, tzinfo=UTC)
    assert due_windows(published, set(), datetime(2026, 12, 2, 23, 59, tzinfo=UTC)) == []
    assert due_windows(published, set(), datetime(2026, 12, 3, 0, 0, tzinfo=UTC)) == ["d1"]
