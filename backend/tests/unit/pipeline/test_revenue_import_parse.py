"""Leitura do CSV do Studio (F4-T11, passo 2): dialeto, cabeçalhos, valores e erros, sem banco."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from autochannel.domain.errors import DomainError
from autochannel.pipeline.revenue_import import (
    detect_dialect,
    normalize_header,
    parse_amount,
    parse_studio_csv,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def _read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_ptbr_fixture_is_parsed() -> None:
    parsed = parse_studio_csv(_read("studio_revenue_ptbr.csv"))
    assert parsed.currency == "USD"
    assert parsed.has_ad_column is True
    assert parsed.has_video is False
    assert parsed.ignored_columns == []
    assert [row.day for row in parsed.rows] == [date(2026, 12, 7), date(2026, 12, 8)]
    assert parsed.rows[0].total == Decimal("1.2300")
    assert parsed.rows[0].ads == Decimal("1.1000")
    assert parsed.rows[0].cpm == "2.4000"
    assert parsed.rows[0].line == 2


def test_english_fixture_is_parsed() -> None:
    parsed = parse_studio_csv(_read("studio_revenue_en.csv"))
    assert parsed.currency == "USD"
    assert len(parsed.rows) == 1
    assert parsed.rows[0].ads == Decimal("1.1000")


def test_semicolon_regional_fixture_uses_decimal_comma_and_thousands() -> None:
    parsed = parse_studio_csv(_read("studio_revenue_ptbr_semicolon.csv"))
    assert parsed.rows[0].total == Decimal("1.2300")
    assert parsed.rows[1].total == Decimal("1234.5600")
    assert parsed.rows[1].ads == Decimal("1000.0000")


def test_utf8_bom_is_accepted() -> None:
    raw = b"\xef\xbb\xbf" + _read("studio_revenue_en.csv")
    parsed = parse_studio_csv(raw)
    assert parsed.currency == "USD"
    assert len(parsed.rows) == 1


def test_total_row_at_the_end_is_ignored() -> None:
    text = b"Data,Receita estimada (USD)\n2026-12-07,1.23\n2026-12-08,0.98\nTotal,2.21\n"
    parsed = parse_studio_csv(text)
    assert len(parsed.rows) == 2


def test_unknown_columns_are_reported_and_ignored() -> None:
    text = "Data,Receita estimada (USD),Visualizações\n2026-12-07,1.23,500\n".encode()
    parsed = parse_studio_csv(text)
    assert parsed.ignored_columns == ["Visualizações"]
    assert parsed.has_ad_column is False


def test_missing_required_columns_are_listed_in_portuguese() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv("Dia,Visualizações\n2026-12-07,500\n".encode())
    assert info.value.code == "import.invalid_csv"
    assert info.value.status == 422
    message = info.value.errors[0]["message"]
    assert "Data" in message
    assert "Receita estimada (USD)" in message


def test_revenue_header_without_currency_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv(b"Data,Receita estimada\n2026-12-07,1.23\n")
    assert "moeda" in info.value.errors[0]["message"]


def test_cp1252_file_is_read_as_fallback() -> None:
    raw = b"Data,Receita estimada (USD),T\xedtulo do v\xeddeo\n2026-12-07,1.23,Fa\xe7a\n"
    parsed = parse_studio_csv(raw)
    assert parsed.rows[0].video_title == "Faça"
    assert parsed.rows[0].total == Decimal("1.2300")


def test_utf8_with_bom_is_read() -> None:
    parsed = parse_studio_csv(b"\xef\xbb\xbfData,Receita estimada (USD)\n2026-12-07,1.23\n")
    assert parsed.rows[0].total == Decimal("1.2300")


def test_utf16_file_has_a_clear_error() -> None:
    raw = "Data,Receita estimada (USD)\n2026-12-07,1.23\n".encode("utf-16")
    with pytest.raises(DomainError) as info:
        parse_studio_csv(raw)
    assert "UTF-16" in info.value.errors[0]["message"]


def test_br_date_format_is_accepted() -> None:
    parsed = parse_studio_csv(b"Data,Receita estimada (USD)\n07/12/2026,1.23\n")
    assert parsed.rows[0].day == date(2026, 12, 7)


def test_future_date_is_rejected_when_today_is_given() -> None:
    raw = b"Data,Receita estimada (USD)\n2026-12-11,1.23\n"
    with pytest.raises(DomainError) as info:
        parse_studio_csv(raw, today=date(2026, 12, 10))
    assert "futuro" in info.value.errors[0]["message"]
    assert parse_studio_csv(raw, today=date(2026, 12, 11)).rows[0].day == date(2026, 12, 11)


def test_quoted_decimal_comma_in_comma_file() -> None:
    parsed = parse_studio_csv(b'Data,Receita estimada (USD)\n2026-12-07,"1,23"\n')
    assert parsed.rows[0].total == Decimal("1.2300")


@pytest.mark.parametrize("value", ["-1.00", "10000000000", "1e20"])
def test_negative_and_huge_values_are_rejected(value: str) -> None:
    raw = f"Data,Receita estimada (USD)\n2026-12-07,{value}\n".encode()
    with pytest.raises(DomainError):
        parse_studio_csv(raw)


def test_total_row_in_any_column_is_ignored() -> None:
    raw = b"Data,Receita estimada (USD),CPM (USD)\n2026-12-07,1.23,2.00\nx,5.00,Total\n"
    assert len(parse_studio_csv(raw).rows) == 1


def test_duplicated_column_goes_to_ignored_columns() -> None:
    raw = b"Data,Receita estimada (USD),Receita estimada (USD)\n2026-12-07,1.23,9.99\n"
    parsed = parse_studio_csv(raw)
    assert parsed.rows[0].total == Decimal("1.2300")
    assert parsed.ignored_columns == ["Receita estimada (USD)"]


def test_row_limit_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("autochannel.pipeline.revenue_import.MAX_ROWS", 2)
    raw = b"Data,Receita estimada (USD)\n2026-12-05,1\n2026-12-06,1\n2026-12-07,1\n"
    with pytest.raises(DomainError) as info:
        parse_studio_csv(raw)
    assert "linhas" in info.value.errors[0]["message"]


def test_video_limit_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("autochannel.pipeline.revenue_import.MAX_VIDEOS", 1)
    raw = b"Data,Receita estimada (USD),ID do video\n2026-12-07,1,a\n2026-12-07,1,b\n"
    with pytest.raises(DomainError) as info:
        parse_studio_csv(raw)
    assert "vídeos distintos" in info.value.errors[0]["message"]


def test_cpm_is_stored_as_a_normalized_number() -> None:
    parsed = parse_studio_csv(b'Data;Receita estimada (USD);CPM (USD)\n2026-12-07;"1,23";"2,5"\n')
    assert parsed.rows[0].cpm == "2.5000"


def test_invalid_date_reports_line() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv(b"Data,Receita estimada (USD)\n2026-12-07,1.23\n12-07-2026,1.00\n")
    assert "linha 3" in info.value.errors[0]["message"]


def test_nonexistent_date_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv(b"Data,Receita estimada (USD)\n2026-02-30,1.23\n")
    assert "inexistente" in info.value.errors[0]["message"]


def test_empty_revenue_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv(b"Data,Receita estimada (USD)\n2026-12-07,\n")
    assert "vazia" in info.value.errors[0]["message"]


def test_empty_file_is_rejected() -> None:
    with pytest.raises(DomainError):
        parse_studio_csv(b"")


def test_file_without_data_rows_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        parse_studio_csv(b"Data,Receita estimada (USD)\n")
    assert "linhas de dados" in info.value.errors[0]["message"]


@pytest.mark.parametrize(
    ("raw", "decimal", "expected"),
    [
        ("1.23", ".", Decimal("1.2300")),
        ("1234.56", ".", Decimal("1234.5600")),
        ("1,234.56", ".", Decimal("1234.5600")),
        ("0", ".", Decimal("0.0000")),
        ("-0.5", ".", Decimal("-0.5000")),
        ("1,23", ",", Decimal("1.2300")),
        ("1.234,56", ",", Decimal("1234.5600")),
        ("12", ",", Decimal("12.0000")),
        (" 2,40 ", ",", Decimal("2.4000")),
        ("1.000", ",", Decimal("1000.0000")),
    ],
)
def test_parse_amount_accepts_the_dialect_format(raw: str, decimal: str, expected: Decimal) -> None:
    assert parse_amount(raw, decimal) == expected


@pytest.mark.parametrize(
    ("raw", "decimal"),
    [
        ("1.23", ","),  # ponto decimal num arquivo de ponto e vírgula
        ("1.23,45", "."),
        ("abc", "."),
        ("", "."),
    ],
)
def test_parse_amount_rejects_ambiguous_values(raw: str, decimal: str) -> None:
    with pytest.raises(ValueError, match="valor inválido"):
        parse_amount(raw, decimal)


def test_detect_dialect_prefers_semicolon_when_it_dominates() -> None:
    assert detect_dialect("Data;Receita estimada (USD)").delimiter == ";"
    assert detect_dialect("Data;Receita estimada (USD)").decimal == ","
    assert detect_dialect("Date,Estimated revenue (USD)").delimiter == ","
    assert detect_dialect("Date,Estimated revenue (USD)").decimal == "."


def test_normalize_header_strips_accents_case_and_currency() -> None:
    assert normalize_header("Receita estimada de anúncios (USD)") == (
        "receita estimada de anuncios",
        "USD",
    )
    assert normalize_header("﻿Data") == ("data", None)
