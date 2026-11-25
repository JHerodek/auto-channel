"""Partes compartilhadas entre Instagram e Facebook (F5-T32)."""

from pathlib import Path

import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.publishers.meta.common import require_numeric_id, stream_file


@pytest.mark.parametrize("good", ["1", "17841400000000000", "9" * 32])
def test_numeric_ids_are_accepted(good: str) -> None:
    require_numeric_id(good, "meta.id")


@pytest.mark.parametrize("bad", ["", "abc", "1/../me", "1?x=2", "12 3", "9" * 33, "١٢٣"])
def test_non_numeric_ids_never_reach_a_url(bad: str) -> None:
    with pytest.raises(PermanentError) as info:
        require_numeric_id(bad, "meta.id")
    assert info.value.code == "meta.id"


async def test_the_file_streams_in_blocks_and_reassembles_exactly(tmp_path: Path) -> None:
    data = bytes(range(256)) * 40  # 10 240 bytes
    path = tmp_path / "a.mp4"
    path.write_bytes(data)

    chunks = [chunk async for chunk in stream_file(path, block_bytes=4096)]

    assert [len(chunk) for chunk in chunks] == [4096, 4096, 2048]
    assert b"".join(chunks) == data


async def test_an_empty_file_yields_nothing(tmp_path: Path) -> None:
    path = tmp_path / "empty.mp4"
    path.write_bytes(b"")

    assert [chunk async for chunk in stream_file(path)] == []
