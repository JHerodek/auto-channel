from datetime import UTC, datetime, timedelta

from autochannel.domain.timeline_drafts import OPS_PER_VERSION, should_freeze

START = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)


def test_ten_operations_freeze_a_version_regardless_of_time() -> None:
    assert should_freeze(OPS_PER_VERSION, START, START) is True


def test_nine_operations_in_under_thirty_seconds_do_not_freeze() -> None:
    assert should_freeze(9, START, START + timedelta(seconds=29)) is False


def test_one_operation_after_thirty_seconds_freezes() -> None:
    assert should_freeze(1, START, START + timedelta(seconds=30)) is True


def test_no_pending_operation_never_freezes() -> None:
    assert should_freeze(0, START, START + timedelta(hours=1)) is False


def test_naive_timestamps_from_sqlite_are_read_as_utc() -> None:
    naive_start = START.replace(tzinfo=None)
    assert should_freeze(1, naive_start, START + timedelta(seconds=30)) is True
