"""Janela móvel e chave por conta do QuotaMeter (F5-T10): funções puras, `now` fixo."""

from datetime import UTC, datetime, timedelta

from autochannel.publishers.quota import (
    CALENDAR_DAY,
    FACEBOOK,
    INSTAGRAM,
    ROLLING_24H,
    QuotaRule,
    check_instants,
    usage_snapshot,
)

NOW = datetime(2026, 11, 24, 21, 0, tzinfo=UTC)


def test_rolling_window_blocks_until_the_oldest_use_leaves() -> None:
    # 25 usos entre 08:00 e 20:00 (de 30 em 30 min); agora são 21:00 e o limite é 25.
    uses = [datetime(2026, 11, 24, 8, 0, tzinfo=UTC) + timedelta(minutes=30 * i) for i in range(25)]

    decision = check_instants(INSTAGRAM, uses, "publish", NOW)

    assert decision.allowed is False
    assert decision.next_available_at == datetime(2026, 11, 25, 8, 0, tzinfo=UTC)


def test_rolling_window_frees_a_slot_after_24_hours() -> None:
    uses = [NOW - timedelta(hours=24, minutes=1)] * 25  # já fora da janela

    decision = check_instants(INSTAGRAM, uses, "publish", NOW)

    assert decision.allowed is True
    assert decision.next_available_at is None


def test_each_account_is_decided_only_by_its_own_uses() -> None:
    rule = QuotaRule(
        platform="instagram",
        daily_limit=2,
        costs={"publish": 1},
        reset_tz="UTC",
        window=ROLLING_24H,
    )
    mine = [NOW - timedelta(hours=1), NOW - timedelta(hours=2)]

    assert check_instants(rule, mine, "publish", NOW).allowed is False
    assert check_instants(rule, mine[:1], "publish", NOW).allowed is True
    assert check_instants(rule, [], "publish", NOW).allowed is True


def test_calendar_day_resets_at_the_local_midnight() -> None:
    today = [NOW - timedelta(hours=h) for h in range(10)]  # 10 usos hoje (UTC)
    yesterday = [NOW - timedelta(days=1)]

    blocked = check_instants(FACEBOOK, today, "publish", NOW)
    free = check_instants(FACEBOOK, yesterday, "publish", NOW)

    assert blocked.allowed is False
    assert blocked.next_available_at == datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
    assert free.allowed is True


def test_a_cost_above_the_limit_never_fits() -> None:
    rule = QuotaRule(
        platform="x", daily_limit=1, costs={"publish": 5}, reset_tz="UTC", window=CALENDAR_DAY
    )

    decision = check_instants(rule, [], "publish", NOW)

    assert decision.allowed is False
    assert decision.next_available_at is None


def test_snapshot_and_decision_agree_on_a_rolling_window() -> None:
    uses = [datetime(2026, 11, 24, 8, 0, tzinfo=UTC) + timedelta(minutes=30 * i) for i in range(25)]

    snapshot = usage_snapshot(INSTAGRAM, uses, NOW)
    decision = check_instants(INSTAGRAM, uses, "publish", NOW)

    assert snapshot.used == 25
    assert snapshot.limit == INSTAGRAM.daily_limit
    # A tela mostra o mesmo reinício que a decisão usa para reagendar.
    assert (
        snapshot.resets_at == decision.next_available_at == datetime(2026, 11, 25, 8, 0, tzinfo=UTC)
    )


def test_snapshot_ignores_uses_older_than_24_hours() -> None:
    old = NOW - timedelta(hours=30)

    snapshot = usage_snapshot(INSTAGRAM, [old], NOW)

    assert snapshot.used == 0
    assert snapshot.resets_at is None  # nada ocupa a janela


def test_snapshot_on_a_calendar_day_counts_only_today() -> None:
    rule = QuotaRule(
        platform="demo",
        daily_limit=3,
        costs={"publish": 1},
        window=CALENDAR_DAY,
        reset_tz="UTC",
    )
    uses = [NOW - timedelta(days=1), NOW - timedelta(hours=1), NOW - timedelta(minutes=5)]

    snapshot = usage_snapshot(rule, uses, NOW)

    assert snapshot.used == 2
    assert snapshot.resets_at == datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
