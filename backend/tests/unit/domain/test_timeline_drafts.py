from datetime import UTC, datetime, timedelta

from autochannel.domain.timeline_drafts import (
    OPS_PER_VERSION,
    paused_since_last_op,
    reached_op_limit,
)

START = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)


def test_ten_operations_freeze_a_version_regardless_of_time() -> None:
    assert reached_op_limit(OPS_PER_VERSION) is True
    assert reached_op_limit(OPS_PER_VERSION - 1) is False


def test_a_pause_under_thirty_seconds_does_not_freeze() -> None:
    assert paused_since_last_op(9, START, START + timedelta(seconds=29)) is False


def test_a_pause_of_thirty_seconds_since_the_last_operation_freezes() -> None:
    assert paused_since_last_op(1, START, START + timedelta(seconds=30)) is True


def test_no_pending_operation_never_freezes() -> None:
    assert paused_since_last_op(0, START, START + timedelta(hours=1)) is False


def test_naive_timestamps_from_sqlite_are_read_as_utc() -> None:
    naive_start = START.replace(tzinfo=None)
    assert paused_since_last_op(1, naive_start, START + timedelta(seconds=30)) is True
