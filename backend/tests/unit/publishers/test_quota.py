"""QuotaMeter (F1-T24b): regras, cálculo e virada do dia no fuso do Pacífico."""

from datetime import UTC, datetime

import pytest

from autochannel.publishers.quota import YOUTUBE, check, local_day, next_reset

NOON_UTC = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def test_seventh_upload_does_not_fit_after_six() -> None:
    used = 6 * 1600

    decision = check(YOUTUBE, used, "videos.insert", NOON_UTC)

    assert used == 9600
    assert decision.allowed is False
    assert decision.units == 1600


def test_exact_limit_is_allowed() -> None:
    decision = check(YOUTUBE, 10_000 - 1600, "videos.insert", NOON_UTC)

    assert decision.allowed is True
    assert decision.next_available_at is None


def test_denied_operation_points_to_next_pacific_midnight_in_utc() -> None:
    decision = check(YOUTUBE, 9600, "videos.insert", NOON_UTC)

    # 18/11 04:00 em Los Angeles (PST) → próxima meia-noite: 19/11 00:00 PST = 19/11 08:00 UTC
    assert decision.next_available_at == datetime(2026, 11, 19, 8, 0, tzinfo=UTC)


def test_unknown_operation_is_rejected() -> None:
    with pytest.raises(ValueError, match="operação desconhecida"):
        check(YOUTUBE, 0, "videos.delete", NOON_UTC)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Antes do início do horário de verão (PST): 07/03 04:00 → 08/03 00:00 PST
        (datetime(2026, 3, 7, 12, 0, tzinfo=UTC), datetime(2026, 3, 8, 8, 0, tzinfo=UTC)),
        # Horário de verão (PDT): 01/07 05:00 → 02/07 00:00 PDT
        (datetime(2026, 7, 1, 12, 0, tzinfo=UTC), datetime(2026, 7, 2, 7, 0, tzinfo=UTC)),
        # Virada do dia no Pacífico, não no UTC: 17/11 23:30 PST já é o dia 17
        (datetime(2026, 11, 18, 7, 30, tzinfo=UTC), datetime(2026, 11, 18, 8, 0, tzinfo=UTC)),
    ],
)
def test_reset_follows_pacific_time_across_dst(now: datetime, expected: datetime) -> None:
    assert next_reset(YOUTUBE, now) == expected


def test_quota_day_is_the_pacific_date_not_utc() -> None:
    assert local_day(datetime(2026, 11, 18, 7, 30, tzinfo=UTC), YOUTUBE).isoformat() == "2026-11-17"
