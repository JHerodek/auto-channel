import shutil
from pathlib import Path

import pytest

from autochannel.domain.errors import DomainError
from autochannel.storage.local import LocalStorage


async def test_put_file_creates_the_destination(tmp_path: Path) -> None:
    src = tmp_path / "in.bin"
    src.write_bytes(b"abc")
    storage = LocalStorage(tmp_path / "root")
    await storage.put_file(src, "projects/p1/video/ab/abc.mp4")
    assert storage.local_path("projects/p1/video/ab/abc.mp4").read_bytes() == b"abc"
    assert await storage.exists("projects/p1/video/ab/abc.mp4")


@pytest.mark.parametrize("key", ["../x", "a/../../x", "/etc/passwd", "", "a\\b", "a//b/../c"])
async def test_unsafe_keys_are_refused(tmp_path: Path, key: str) -> None:
    storage = LocalStorage(tmp_path / "root")
    with pytest.raises(DomainError) as info:
        storage.local_path(key)
    assert info.value.code == "storage.invalid_key"


async def test_failure_mid_copy_leaves_no_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "in.bin"
    src.write_bytes(b"x" * 10)

    def boom(reader: object, writer: object, block: int) -> None:
        raise OSError("disco cheio (simulado)")

    monkeypatch.setattr(shutil, "copyfileobj", boom)
    storage = LocalStorage(tmp_path / "root")
    with pytest.raises(OSError, match="disco cheio"):
        await storage.put_file(src, "projects/p1/video/ab/abc.mp4")
    assert not await storage.exists("projects/p1/video/ab/abc.mp4")
    leftovers = list((tmp_path / "root").rglob("*"))
    assert all(path.is_dir() for path in leftovers)


async def test_delete_is_idempotent(tmp_path: Path) -> None:
    src = tmp_path / "in.bin"
    src.write_bytes(b"x")
    storage = LocalStorage(tmp_path / "root")
    await storage.put_file(src, "k/a.bin")
    await storage.delete("k/a.bin")
    await storage.delete("k/a.bin")
    assert not await storage.exists("k/a.bin")
