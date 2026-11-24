"""Cota da YouTube Analytics (F4-T01): três consultas por publicação consomem três unidades."""

from datetime import UTC, datetime

from autochannel.publishers.quota import YOUTUBE_ANALYTICS, check

NOON_UTC = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def test_three_reports_consume_three_units() -> None:
    used = 0
    for _ in range(3):
        decision = check(YOUTUBE_ANALYTICS, used, "reports.query", NOON_UTC)
        assert decision.allowed is True
        used += decision.units

    assert used == 3


def test_analytics_quota_is_separate_from_the_data_api() -> None:
    assert YOUTUBE_ANALYTICS.platform == "youtube_analytics"
    assert YOUTUBE_ANALYTICS.platform != "youtube"


def test_exhausted_analytics_quota_defers_to_the_next_pacific_midnight() -> None:
    decision = check(YOUTUBE_ANALYTICS, YOUTUBE_ANALYTICS.daily_limit, "reports.query", NOON_UTC)

    assert decision.allowed is False
    assert decision.next_available_at is not None
    assert decision.next_available_at > NOON_UTC
