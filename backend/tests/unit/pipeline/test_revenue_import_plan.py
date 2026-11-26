"""Entradas de receita a partir do CSV do Studio (F4-T11, passo 3), sem banco."""

import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from autochannel.domain.errors import DomainError
from autochannel.pipeline.revenue_import import parse_studio_csv, plan_entries

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
PROJECT = uuid.UUID("00000000-0000-4000-8000-000000000001")
PUBLICATION = uuid.UUID("00000000-0000-4000-8000-0000000000aa")


def _plan(text: str, publications: dict[str, uuid.UUID] | None = None):  # type: ignore[no-untyped-def]
    return plan_entries(PROJECT, parse_studio_csv(text.encode()), publications or {})


def test_fixture_yields_ads_and_other_per_day_with_source_studio() -> None:
    raw = (FIXTURES / "studio_revenue_ptbr.csv").read_bytes()
    planned, warnings = plan_entries(PROJECT, parse_studio_csv(raw), {})
    assert warnings == []
    assert [row.day for row in planned] == [date(2026, 12, 7), date(2026, 12, 8)]
    first = planned[0].entries
    assert [(e.stream, e.amount) for e in first] == [
        ("ads", Decimal("1.1000")),
        ("other", Decimal("0.1300")),
    ]
    for entry in first:
        assert entry.source == "studio_csv"
        assert entry.currency == "USD"
        assert entry.amount_usd == entry.amount
        assert entry.is_estimated is True
        assert entry.publication_id is None
    assert first[0].metrics == {"cpm": "2.4000"}
    assert first[1].metrics is None


@pytest.mark.parametrize(
    ("text", "expected_other"),
    [
        (
            "Data,Receita estimada (USD),Receita estimada de anúncios (USD)\n"
            "2026-12-07,1.00,1.20\n",
            "0",
        ),
        (
            "Data,Receita estimada (USD),Receita estimada de anúncios (USD)\n"
            "2026-12-07,2.00,0.50\n",
            "1.5000",
        ),
    ],
)
def test_other_is_total_minus_ads_never_negative(text: str, expected_other: str) -> None:
    planned, _ = _plan(text)
    other = next(e for e in planned[0].entries if e.stream == "other")
    assert other.amount == Decimal(expected_other).quantize(Decimal("0.0001"))


def test_without_ad_column_all_revenue_goes_to_other_with_warning() -> None:
    planned, warnings = _plan("Data,Receita estimada (USD)\n2026-12-07,1.23\n")
    assert [(e.stream, e.amount) for e in planned[0].entries] == [("other", Decimal("1.2300"))]
    assert "sem coluna de receita de anúncios" in warnings[0]


def test_non_usd_currency_leaves_amount_usd_empty() -> None:
    text = "Data,Receita estimada (BRL),Receita estimada de anúncios (BRL)\n2026-12-07,6.10,5.00\n"
    planned, _ = _plan(text)
    assert all(e.currency == "BRL" for e in planned[0].entries)
    assert all(e.amount_usd is None for e in planned[0].entries)


def test_blank_ad_cell_counts_as_zero() -> None:
    text = "Data,Receita estimada (USD),Receita estimada de anúncios (USD)\n2026-12-07,1.00,\n"
    planned, _ = _plan(text)
    ads = next(e for e in planned[0].entries if e.stream == "ads")
    other = next(e for e in planned[0].entries if e.stream == "other")
    assert ads.amount == Decimal("0.0000")
    assert other.amount == Decimal("1.0000")


def test_video_rows_link_to_publication_by_external_id() -> None:
    text = (
        "ID do vídeo,Título do vídeo,Data,Receita estimada (USD),"
        "Receita estimada de anúncios (USD)\n"
        "vid-0001,Sono,2026-12-07,1.00,0.40\n"
    )
    planned, warnings = _plan(text, {"vid-0001": PUBLICATION})
    assert warnings == []
    assert all(e.publication_id == PUBLICATION for e in planned[0].entries)


def test_unknown_video_is_skipped_with_warning_naming_it() -> None:
    text = (
        "ID do vídeo,Título do vídeo,Data,Receita estimada (USD),"
        "Receita estimada de anúncios (USD)\n"
        "vid-9999,Vídeo antigo,2026-12-07,1.00,0.40\n"
    )
    planned, warnings = _plan(text, {})
    assert planned == []
    assert "Vídeo antigo" in warnings[0]


def test_same_day_repeated_is_rejected_by_line() -> None:
    text = "Data,Receita estimada (USD)\n2026-12-07,1.00\n2026-12-07,2.00\n"
    with pytest.raises(DomainError) as info:
        _plan(text)
    assert "linha 3" in info.value.errors[0]["message"]


def test_same_video_same_day_repeated_is_rejected() -> None:
    text = (
        "ID do vídeo,Data,Receita estimada (USD)\n"
        "vid-0001,2026-12-07,1.00\n"
        "vid-0001,2026-12-07,2.00\n"
    )
    with pytest.raises(DomainError):
        _plan(text, {"vid-0001": PUBLICATION})


def test_empty_video_id_is_rejected() -> None:
    text = "ID do vídeo,Data,Receita estimada (USD)\n,2026-12-07,1.00\n"
    with pytest.raises(DomainError) as info:
        _plan(text, {})
    assert "ID do vídeo vazio" in info.value.errors[0]["message"]


def _plan_raw(raw: bytes, **kwargs: object) -> tuple[list, list[str]]:  # type: ignore[type-arg]
    from autochannel.pipeline.revenue_import import parse_studio_csv, plan_entries

    return plan_entries(uuid.uuid4(), parse_studio_csv(raw), {}, **kwargs)  # type: ignore[arg-type]


def test_ads_above_total_warns_and_keeps_other_at_zero() -> None:
    header = "Data,Receita estimada (USD),Receita estimada de anúncios (USD)"
    planned, warnings = _plan_raw(f"{header}\n2026-12-07,1.00,1.10\n".encode())
    assert planned[0].entries[1].amount == Decimal("0.0000")
    assert any("passa do total" in warning for warning in warnings)


def test_foreign_currency_without_rate_warns_and_with_rate_converts() -> None:
    raw = b"Data,Receita estimada (BRL)\n2026-12-07,10.00\n"
    planned, warnings = _plan_raw(raw)
    assert planned[0].entries[0].amount_usd is None
    assert any("taxa de c" in warning for warning in warnings)
    planned, warnings = _plan_raw(raw, fx_rate=Decimal("5"))
    assert planned[0].entries[0].amount_usd == Decimal("2.0000")
    assert warnings == [
        "sem coluna de receita de anúncios: a receita inteira foi gravada como 'outros'"
    ]


def test_repeated_date_without_video_id_explains_the_cause() -> None:
    raw = (
        b"Data,Receita estimada (USD),T\xc3\xadtulo do v\xc3\xaddeo\n"
        b"2026-12-07,1.00,A\n2026-12-07,2.00,B\n"
    )
    with pytest.raises(DomainError) as info:
        _plan_raw(raw)
    assert "ID do v" in info.value.errors[0]["message"]
