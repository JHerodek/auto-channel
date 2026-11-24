from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from autochannel.pipeline.strategy.posting_times import (
    NICHE_SOURCE,
    OWN_SOURCE,
    PostPerf,
    heat_matrix,
    suggest_slots,
)

TZ = "America/Sao_Paulo"
TUESDAY = 1  # índice da terça (segunda = 0)
THURSDAY = 3


def _cell(matrix: list[list[float | None]], day: int, hour: int) -> float | None:
    return matrix[day][hour]


def test_example_normalizes_by_the_peak_mean() -> None:
    # Terça 12h local (São Paulo = UTC-3 → 15:00 UTC): views [100, 140, 120], média 120.
    tuesday_noon = [
        PostPerf(datetime(2026, 11, 24, 15, 0, tzinfo=UTC), views) for views in (100, 140, 120)
    ]
    # Quinta 19h local (22:00 UTC): views [240, 240], média 240 → pico.
    thursday_evening = [
        PostPerf(datetime(2026, 11, 26, 22, 0, tzinfo=UTC), views) for views in (240, 240)
    ]

    matrix = heat_matrix(tuesday_noon + thursday_evening, TZ)

    assert len(matrix) == 7
    assert all(len(row) == 24 for row in matrix)
    assert _cell(matrix, THURSDAY, 19) == pytest.approx(1.0)
    assert _cell(matrix, TUESDAY, 12) == pytest.approx(0.5)
    filled = {(d, h) for d in range(7) for h in range(24) if matrix[d][h] is not None}
    assert filled == {(TUESDAY, 12), (THURSDAY, 19)}


def test_no_posts_gives_all_none() -> None:
    matrix = heat_matrix([], TZ)
    assert all(cell is None for row in matrix for cell in row)


def test_post_at_2330_utc_lands_on_local_hour_20() -> None:
    # 2026-11-24 23:30 UTC é terça 20:30 em São Paulo.
    matrix = heat_matrix([PostPerf(datetime(2026, 11, 24, 23, 30, tzinfo=UTC), 50.0)], TZ)
    assert _cell(matrix, TUESDAY, 20) == pytest.approx(1.0)
    assert _cell(matrix, TUESDAY, 23) is None


def test_day_changes_with_the_project_timezone() -> None:
    # 2026-11-24 02:00 UTC é segunda 23:00 em São Paulo, mas terça 02:00 em UTC.
    post = [PostPerf(datetime(2026, 11, 24, 2, 0, tzinfo=UTC), 80.0)]

    local = heat_matrix(post, TZ)
    utc = heat_matrix(post, "UTC")

    assert _cell(local, 0, 23) == pytest.approx(1.0)
    assert _cell(utc, TUESDAY, 2) == pytest.approx(1.0)


def test_zero_views_everywhere_does_not_divide_by_zero() -> None:
    matrix = heat_matrix([PostPerf(datetime(2026, 11, 24, 15, 0, tzinfo=UTC), 0.0)], TZ)
    assert _cell(matrix, TUESDAY, 12) == 0.0


def test_naive_datetime_is_refused() -> None:
    with pytest.raises(ValueError, match="fuso"):
        heat_matrix([PostPerf(datetime(2026, 11, 24, 15, 0), 10.0)], TZ)


# --- Passo 2: sugestão de agendamento ---------------------------------------------------------

SAO_PAULO = ZoneInfo(TZ)


def _local(year: int, month: int, day: int, hour: int) -> datetime:
    """Horário de parede em São Paulo, convertido para UTC (o que o banco guarda)."""
    return datetime(year, month, day, hour, tzinfo=SAO_PAULO).astimezone(UTC)


# Terça 2026-11-24 10:00 em São Paulo = 13:00 UTC.
TUESDAY_10H = datetime(2026, 11, 24, 13, 0, tzinfo=UTC)


def test_insufficient_data_returns_niche_defaults_from_now() -> None:
    slots = suggest_slots([], TZ, TUESDAY_10H, count=3)

    assert [slot.starts_at_utc for slot in slots] == [
        _local(2026, 11, 24, 12),  # terça 12:00
        _local(2026, 11, 24, 18),  # terça 18:00
        _local(2026, 11, 25, 12),  # quarta 12:00
    ]
    assert {slot.source for slot in slots} == {NICHE_SOURCE}


def test_niche_defaults_skip_weekends() -> None:
    saturday_morning = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)  # sábado 06:00 em SP
    slots = suggest_slots([], TZ, saturday_morning, count=1)
    assert slots[0].starts_at_utc == _local(2026, 11, 30, 12)  # segunda 12:00


def test_short_history_with_enough_posts_still_uses_niche_defaults() -> None:
    # 8 posts, mas o primeiro há só 10 dias: a história não chega a 4 semanas.
    recent = [PostPerf(_local(2026, 11, 14, 12) + timedelta(days=day), 300.0) for day in range(8)]
    slots = suggest_slots(recent, TZ, TUESDAY_10H, count=2)
    assert {slot.source for slot in slots} == {NICHE_SOURCE}


def _own_history() -> list[PostPerf]:
    """8 posts com histórico de 50 dias; célula com 1 post (segunda 9h) deve ser ignorada."""
    return [
        PostPerf(_local(2026, 10, 8, 19), 240.0),  # quinta 19h
        PostPerf(_local(2026, 10, 15, 19), 240.0),  # quinta 19h → média 240, n=2
        PostPerf(_local(2026, 10, 6, 12), 100.0),  # terça 12h
        PostPerf(_local(2026, 10, 13, 12), 140.0),
        PostPerf(_local(2026, 10, 20, 12), 120.0),  # terça 12h → média 120, n=3
        PostPerf(_local(2026, 10, 6, 18), 110.0),  # terça 18h
        PostPerf(_local(2026, 10, 13, 18), 110.0),  # terça 18h → média 110, n=2
        PostPerf(_local(2026, 10, 5, 9), 999.0),  # segunda 9h, único post: ignorada
    ]


def test_own_data_picks_best_cells_in_the_future_without_repeating_a_day() -> None:
    slots = suggest_slots(_own_history(), TZ, TUESDAY_10H, count=3)

    assert [slot.starts_at_utc for slot in slots] == [
        _local(2026, 11, 26, 19),  # quinta 19h (média 240)
        _local(2026, 11, 24, 12),  # terça 12h de hoje, ainda no futuro (média 120)
    ]
    # Terça 18h (média 110) cairia no mesmo dia da terça 12h e é pulada.
    assert {slot.source for slot in slots} == {OWN_SOURCE}
    assert (slots[0].weekday, slots[0].hour) == (3, 19)


def test_own_data_moves_past_slots_to_next_week() -> None:
    later_today = datetime(2026, 11, 24, 16, 0, tzinfo=UTC)  # terça 13:00 em SP
    slots = suggest_slots(_own_history(), TZ, later_today, count=3)

    assert [slot.starts_at_utc for slot in slots] == [
        _local(2026, 11, 26, 19),
        _local(2026, 12, 1, 12),  # terça 12h já passou: vai para a próxima semana
        _local(2026, 11, 24, 18),  # terça 18h ainda não passou e é outro dia
    ]
    assert all(slot.starts_at_utc >= later_today for slot in slots)


def test_no_cell_with_two_posts_falls_back_to_niche_defaults() -> None:
    # 8 posts em horas diferentes: nenhuma célula (dia x hora) tem 2 posts.
    spread = [PostPerf(_local(2026, 10, 5 + index, 8 + index), 50.0) for index in range(8)]
    slots = suggest_slots(spread, TZ, TUESDAY_10H, count=1)
    assert {slot.source for slot in slots} == {NICHE_SOURCE}


def test_naive_now_is_refused() -> None:
    with pytest.raises(ValueError, match="fuso"):
        suggest_slots([], TZ, datetime(2026, 11, 24, 13, 0))
