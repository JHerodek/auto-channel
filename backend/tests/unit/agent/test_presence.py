from datetime import UTC, datetime, timedelta

import pytest

from autochannel.agent.presence import agent_status

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("status", "seconds_ago", "expected"),
    [
        ("online", 10, "online"),
        ("online", 60, "offline"),
        ("offline", 10, "online"),
        ("revoked", 10, "revoked"),
        ("revoked", 600, "revoked"),
    ],
)
def test_agent_status_table(status: str, seconds_ago: int, expected: str) -> None:
    assert agent_status(status, NOW - timedelta(seconds=seconds_ago), NOW) == expected


def test_never_seen_is_offline() -> None:
    assert agent_status("offline", None, NOW) == "offline"


def test_naive_datetime_from_sqlite_is_read_as_utc() -> None:
    naive = datetime(2026, 11, 26, 11, 59, 50)
    assert agent_status("offline", naive, NOW) == "online"
