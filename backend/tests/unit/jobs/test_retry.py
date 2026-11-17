import random

from autochannel.jobs.retry import RetryPolicy, compute_delay

POLICY = RetryPolicy(max_attempts=3, base_seconds=30, factor=2, max_seconds=3600)


def test_first_attempt_delay_is_between_half_and_full_base() -> None:
    rng = random.Random(1)  # noqa: S311 (jitter determinístico em teste)

    delay = compute_delay(1, POLICY, rng)

    assert 15 <= delay <= 30


def test_delay_never_exceeds_the_cap() -> None:
    rng = random.Random(1)  # noqa: S311 (jitter determinístico em teste)

    assert compute_delay(20, POLICY, rng) <= 3600


def test_ceiling_doubles_each_attempt_until_the_cap() -> None:
    for attempt, ceiling in [(1, 30), (2, 60), (3, 120), (4, 240)]:
        delay = compute_delay(attempt, POLICY, random.Random(attempt))  # noqa: S311
        assert ceiling / 2 <= delay <= ceiling
