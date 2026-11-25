"""Precedência entre fontes de receita (F4-T11, passo 4): função pura, sem banco."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from autochannel.pipeline.revenue_sources import pick_effective

DAY = date(2026, 12, 7)
VIDEO = UUID("00000000-0000-4000-8000-0000000000aa")


@dataclass(frozen=True)
class Fake:
    source: str
    stream: str
    occurred_on: date
    amount: Decimal
    publication_id: UUID | None = None


def _picked(entries: list[Fake]) -> list[tuple[str, str, str]]:
    return [(e.source, e.stream, str(e.amount)) for e in pick_effective(entries)]


def test_studio_csv_wins_over_api_for_the_same_day() -> None:
    entries = [
        Fake("youtube_api", "ads", DAY, Decimal("0.90")),
        Fake("youtube_api", "other", DAY, Decimal("0.30")),
        Fake("studio_csv", "ads", DAY, Decimal("1.10")),
        Fake("studio_csv", "other", DAY, Decimal("0.13")),
    ]
    assert _picked(entries) == [
        ("studio_csv", "ads", "1.10"),
        ("studio_csv", "other", "0.13"),
    ]


def test_api_alone_is_kept_when_there_is_no_csv() -> None:
    entries = [Fake("youtube_api", "ads", DAY, Decimal("1.20"))]
    assert _picked(entries) == [("youtube_api", "ads", "1.20")]


def test_days_without_csv_keep_api_even_when_another_day_has_csv() -> None:
    other_day = date(2026, 12, 8)
    entries = [
        Fake("youtube_api", "ads", DAY, Decimal("1.20")),
        Fake("studio_csv", "ads", other_day, Decimal("2.00")),
    ]
    assert _picked(entries) == [
        ("youtube_api", "ads", "1.20"),
        ("studio_csv", "ads", "2.00"),
    ]


def test_csv_does_not_mix_with_api_streams_of_the_same_day() -> None:
    entries = [
        Fake("youtube_api", "ads", DAY, Decimal("0.90")),
        Fake("youtube_api", "youtube_premium", DAY, Decimal("0.05")),
        Fake("studio_csv", "ads", DAY, Decimal("1.10")),
    ]
    assert _picked(entries) == [("studio_csv", "ads", "1.10")]


def test_manual_entry_overrides_only_its_stream() -> None:
    entries = [
        Fake("studio_csv", "ads", DAY, Decimal("1.10")),
        Fake("studio_csv", "other", DAY, Decimal("0.13")),
        Fake("manual", "ads", DAY, Decimal("1.50")),
    ]
    assert _picked(entries) == [
        ("manual", "ads", "1.50"),
        ("studio_csv", "other", "0.13"),
    ]


def test_manual_stream_that_api_does_not_have_is_added() -> None:
    entries = [
        Fake("youtube_api", "ads", DAY, Decimal("1.20")),
        Fake("manual", "affiliate", DAY, Decimal("4.00")),
    ]
    assert _picked(entries) == [
        ("youtube_api", "ads", "1.20"),
        ("manual", "affiliate", "4.00"),
    ]


def test_per_video_csv_replaces_the_channel_level_api_total_of_the_day() -> None:
    other_video = UUID("00000000-0000-4000-8000-0000000000bb")
    entries = [
        Fake("youtube_api", "ads", DAY, Decimal("1.20")),
        Fake("studio_csv", "ads", DAY, Decimal("0.80"), publication_id=VIDEO),
        Fake("studio_csv", "ads", DAY, Decimal("0.43"), publication_id=other_video),
    ]
    picked = pick_effective(entries)
    assert {e.source for e in picked} == {"studio_csv"}
    assert sum(e.amount for e in picked) == Decimal("1.23")


def test_api_stays_on_days_that_the_per_video_csv_does_not_cover() -> None:
    entries = [
        Fake("studio_csv", "ads", DAY, Decimal("0.80"), publication_id=VIDEO),
        Fake("youtube_api", "ads", date(2026, 12, 8), Decimal("1.00")),
    ]
    assert _picked(entries) == [
        ("studio_csv", "ads", "0.80"),
        ("youtube_api", "ads", "1.00"),
    ]


def test_empty_input_returns_empty_list() -> None:
    assert pick_effective([]) == []
