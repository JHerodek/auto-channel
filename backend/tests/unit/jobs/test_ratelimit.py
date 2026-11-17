from datetime import UTC, datetime, timedelta

from autochannel.jobs.ratelimit import BucketState, Limits, next_midnight, try_acquire

T0 = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


def _full_bucket(rpm: int, now: datetime = T0) -> BucketState:
    return BucketState(
        tokens=float(rpm),
        refilled_at=now,
        day_used=0,
        day_resets_at=next_midnight(now, "America/Los_Angeles"),
    )


def test_ten_per_minute_allows_ten_then_waits_six_seconds() -> None:
    limits = Limits(rpm=10)
    state = _full_bucket(10)

    results = [try_acquire(state, limits, T0) for _ in range(10)]
    eleventh = try_acquire(state, limits, T0)

    assert all(r.allowed for r in results)
    assert not eleventh.allowed
    assert eleventh.reason == "rpm"
    assert abs(eleventh.wait_seconds - 6.0) < 1e-6


def test_after_the_wait_one_more_is_allowed() -> None:
    limits = Limits(rpm=10)
    state = _full_bucket(10)
    for _ in range(10):
        try_acquire(state, limits, T0)

    later = T0 + timedelta(seconds=6)

    assert try_acquire(state, limits, later).allowed


def test_daily_quota_denies_fourth_and_resets_at_local_midnight() -> None:
    limits = Limits(rpd=3)
    state = _full_bucket(0)  # sem rpm: só a cota diária

    for _ in range(3):
        assert try_acquire(state, limits, T0).allowed
    fourth = try_acquire(state, limits, T0)
    assert not fourth.allowed
    assert fourth.reason == "rpd"

    after_reset = state.day_resets_at + timedelta(seconds=1)
    again = try_acquire(state, limits, after_reset)
    assert again.allowed
    assert state.day_used == 1


def test_no_limits_always_allows() -> None:
    state = _full_bucket(0)

    assert all(try_acquire(state, Limits(), T0).allowed for _ in range(1000))


def test_penalty_denies_with_remaining_wait() -> None:
    limits = Limits(rpm=10)
    state = _full_bucket(10)
    state.penalty_until = T0 + timedelta(seconds=30)

    decision = try_acquire(state, limits, T0 + timedelta(seconds=10))

    assert not decision.allowed
    assert decision.reason == "penalty"
    assert abs(decision.wait_seconds - 20.0) < 1e-6
