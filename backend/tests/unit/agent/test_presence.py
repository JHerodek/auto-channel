from datetime import UTC, datetime, timedelta

import pytest

from autochannel.agent.presence import agent_status

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("status", "seconds_ago", "expected"),
    [
        ("offline", 10, "online"),
        ("offline", 45, "online"),
        ("offline", 60, "offline"),
        ("online", 120, "offline"),
        ("revoked", 1, "revoked"),
        ("revoked", 999, "revoked"),
    ],
)
def test_agent_status_table(status: str, seconds_ago: int, expected: str) -> None:
    last_seen = NOW - timedelta(seconds=seconds_ago)
    assert agent_status(status=status, last_seen_at=last_seen, now=NOW) == expected


def test_agent_without_heartbeat_is_offline() -> None:
    assert agent_status(status="offline", last_seen_at=None, now=NOW) == "offline"
