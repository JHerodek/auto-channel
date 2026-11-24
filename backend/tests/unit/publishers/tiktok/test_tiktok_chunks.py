"""Partição do upload em partes do TikTok (F5-T04): exemplo da documentação e propriedades."""

import itertools

import pytest

from autochannel.publishers.tiktok.chunks import MAX_CHUNKS, plan_chunks

MB = 1024 * 1024


def test_documentation_example_gives_five_parts_and_a_longer_last_one() -> None:
    ranges = plan_chunks(50_000_123, 10_000_000)

    assert len(ranges) == 5
    assert ranges[0] == (0, 9_999_999)
    assert ranges[-1] == (40_000_000, 50_000_122)
    assert ranges[-1][1] - ranges[-1][0] + 1 == 10_000_123


def test_a_file_exactly_one_chunk_long_is_one_part() -> None:
    assert plan_chunks(10 * MB, 10 * MB) == [(0, 10 * MB - 1)]


def test_a_file_under_the_minimum_is_one_part_even_if_small() -> None:
    assert plan_chunks(1, 5 * MB) == [(0, 0)]


def test_more_than_1000_parts_is_refused() -> None:
    with pytest.raises(ValueError, match="partes demais"):
        plan_chunks(1001 * 5 * MB, 5 * MB)


def test_chunk_size_outside_5_to_64_mb_is_refused() -> None:
    with pytest.raises(ValueError, match="5 MB a 64 MB"):
        plan_chunks(100 * MB, 65 * MB)


@pytest.mark.parametrize("size", [5 * MB, 5 * MB + 1, 37 * MB + 7, 1000 * MB + 3])
@pytest.mark.parametrize("chunk", [5 * MB, 8 * MB, 64 * MB])
def test_ranges_are_contiguous_and_cover_the_file(size: int, chunk: int) -> None:
    if size // chunk > MAX_CHUNKS:
        return
    ranges = plan_chunks(size, chunk)

    assert ranges[0][0] == 0
    assert ranges[-1][1] == size - 1
    for (_, end), (start, _) in itertools.pairwise(ranges):
        assert start == end + 1
    assert len(ranges) == max(1, size // chunk)
