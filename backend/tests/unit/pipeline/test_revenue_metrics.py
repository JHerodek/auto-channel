"""Métricas do painel de receita (F4-T13, passo 1): função pura, sem banco."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.pipeline.revenue_metrics import (
    cpm,
    cpm_of,
    daily_series,
    effective_lines,
    estimated_usd,
    margin,
    margin_pct,
    monthly_rows,
    rpm,
    share_pct,
    total_usd,
    video_rows,
)

DAY = date(2026, 12, 7)
VIDEO = UUID("00000000-0000-4000-8000-0000000000aa")


def _entry(
    source: str,
    stream: str,
    amount: str,
    *,
    day: date = DAY,
    publication_id: UUID | None = None,
    metrics: dict[str, object] | None = None,
) -> RevenueEntry:
    value = Decimal(amount)
    return RevenueEntry(
        source=source,
        stream=stream,
        occurred_on=day,
        publication_id=publication_id,
        amount=value,
        currency="USD",
        amount_usd=value,
        is_estimated=source != "manual",
        metrics=metrics,
    )


def test_rpm_matches_the_example() -> None:
    assert rpm(Decimal("12.40"), 8000) == Decimal("1.55")


def test_rpm_without_views_is_none() -> None:
    assert rpm(Decimal("12.40"), 0) is None


def test_cpm_uses_ad_impressions() -> None:
    assert cpm(Decimal("3.00"), 1000) == Decimal("3.00")
    assert cpm(Decimal("3.00"), 0) is None


def test_margin_and_margin_pct_match_the_example() -> None:
    value = margin(Decimal("12.40"), Decimal("3.10"))
    assert value == Decimal("9.30")
    assert margin_pct(Decimal("12.40"), value) == Decimal("75.0")


def test_negative_margin_keeps_the_sign() -> None:
    value = margin(Decimal("1.00"), Decimal("3.00"))
    assert value == Decimal("-2.00")
    assert margin_pct(Decimal("1.00"), value) == Decimal("-200.0")


def test_margin_pct_without_revenue_is_none() -> None:
    assert margin_pct(Decimal("0"), Decimal("-1.00")) is None


def test_share_pct_without_total_is_none() -> None:
    assert share_pct(Decimal("1"), Decimal("0")) is None
    assert share_pct(Decimal("1"), Decimal("4")) == Decimal("25.0")


def test_two_streams_of_the_same_day_add_up() -> None:
    lines, skipped = effective_lines(
        [_entry("youtube_api", "ads", "2.00"), _entry("youtube_api", "other", "0.50")]
    )
    assert skipped == 0
    assert total_usd(lines) == Decimal("2.50")


def test_csv_wins_over_api_for_the_same_day_and_no_double_count() -> None:
    lines, _ = effective_lines(
        [
            _entry("youtube_api", "ads", "0.90"),
            _entry("youtube_api", "other", "0.30"),
            _entry("studio_csv", "ads", "1.10"),
        ]
    )
    assert total_usd(lines) == Decimal("1.10")


def test_manual_entry_adds_to_youtube_streams_without_replacing_them() -> None:
    lines, _ = effective_lines(
        [_entry("youtube_api", "ads", "2.00"), _entry("manual", "affiliate", "5.00")]
    )
    assert total_usd(lines) == Decimal("7.00")
    assert estimated_usd(lines) == Decimal("2.00")


def test_entry_without_usd_value_is_counted_as_skipped() -> None:
    entry = _entry("manual", "affiliate", "10.00")
    entry.amount_usd = None
    lines, skipped = effective_lines([entry])
    assert lines == []
    assert skipped == 1


def test_daily_series_groups_by_source_and_by_stream() -> None:
    lines, _ = effective_lines(
        [
            _entry("youtube_api", "ads", "2.00"),
            _entry("manual", "affiliate", "5.00"),
        ]
    )
    assert daily_series(lines, "source") == {
        DAY: {"manual": Decimal("5.00"), "youtube_api": Decimal("2.00")}
    }
    assert daily_series(lines, "stream") == {
        DAY: {"affiliate": Decimal("5.00"), "ads": Decimal("2.00")}
    }


def test_monthly_rows_put_costs_next_to_revenue() -> None:
    lines, _ = effective_lines([_entry("youtube_api", "ads", "12.40", day=date(2026, 11, 30))])
    rows = monthly_rows(lines, {date(2026, 11, 2): Decimal("3.10")})
    assert [(r.month, r.revenue_usd, r.cost_usd, r.margin_usd) for r in rows] == [
        ("2026-11", Decimal("12.40"), Decimal("3.10"), Decimal("9.30"))
    ]


def test_monthly_rows_include_months_with_only_cost() -> None:
    rows = monthly_rows([], {date(2026, 10, 5): Decimal("1.00")})
    assert [(r.month, r.margin_usd) for r in rows] == [("2026-10", Decimal("-1.00"))]


def test_video_rows_put_the_channel_without_video_on_its_own_row() -> None:
    lines, _ = effective_lines(
        [
            _entry("manual", "affiliate", "4.00", publication_id=VIDEO),
            _entry("youtube_api", "ads", "10.00"),
        ]
    )
    rows = video_rows(lines, {VIDEO: 2000})
    assert [(r.publication_id, r.revenue_usd) for r in rows] == [
        (None, Decimal("10.00")),
        (VIDEO, Decimal("4.00")),
    ]
    assert rows[1].views == 2000
    assert rows[1].rpm == Decimal("2.00")
    assert rows[0].rpm is None


def test_cpm_only_from_ad_lines_with_impressions() -> None:
    lines, _ = effective_lines(
        [
            _entry("youtube_api", "ads", "3.00", metrics={"ad_impressions": 1000}),
            _entry("youtube_api", "other", "9.00"),
        ]
    )
    assert cpm_of(lines) == Decimal("3.00")
    no_metrics, _ = effective_lines([_entry("youtube_api", "ads", "3.00")])
    assert cpm_of(no_metrics) is None
