"""Janela de coleta da receita (F4-T10): função pura, datas fixas."""

from datetime import UTC, date, datetime

import pytest

from autochannel.pipeline.revenue import collection_range


def _now(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "last", "floor", "expected"),
    [
        # primeira coleta: 90 dias para trás, até ontem
        (date(2026, 12, 10), None, None, (date(2026, 9, 11), date(2026, 12, 9))),
        # rotina: regrava D-3..D-1 (exemplo da ficha)
        (date(2026, 12, 10), date(2026, 12, 9), None, (date(2026, 12, 7), date(2026, 12, 9))),
        # buraco antigo: começa no dia seguinte ao último coletado
        (date(2026, 12, 10), date(2026, 12, 1), None, (date(2026, 12, 2), date(2026, 12, 9))),
        # último coletado muito antigo: limitado a 90 dias
        (date(2026, 12, 10), date(2026, 1, 1), None, (date(2026, 9, 11), date(2026, 12, 9))),
        # conta nova: o início não é anterior ao floor
        (date(2026, 12, 10), None, date(2026, 11, 1), (date(2026, 11, 1), date(2026, 12, 9))),
        (
            date(2026, 12, 10),
            date(2026, 1, 1),
            date(2026, 11, 1),
            (date(2026, 11, 1), date(2026, 12, 9)),
        ),
        # floor depois de ontem: nada a buscar
        (date(2026, 12, 10), None, date(2026, 12, 10), None),
        # primeiro dia do ano: o mês vira sem quebrar
        (date(2027, 1, 2), date(2027, 1, 1), None, (date(2026, 12, 30), date(2027, 1, 1))),
    ],
)
def test_collection_range_table(
    now: date,
    last: date | None,
    floor: date | None,
    expected: tuple[date, date] | None,
) -> None:
    assert collection_range(_now(now), last, floor=floor) == expected
