import hashlib
import os
from pathlib import Path

import pytest

from autochannel.config import DataPaths, installation_paths
from autochannel.repair.caches import check_ffmpeg, clear_cache, ensure_folders
from autochannel.repair.report import Status


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _fake_tool(path: Path, exit_code: int) -> Path:
    path.write_text(f"#!/bin/sh\nexit {exit_code}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _paths_for(data: Path) -> DataPaths:
    return installation_paths(data)


def test_cache_is_emptied_and_storage_is_untouched(tmp_path: Path) -> None:
    data = tmp_path / "data"
    storage = data / "storage" / "projeto-1"
    storage.mkdir(parents=True)
    (storage / "video.mp4").write_bytes(b"video" * 1000)
    (storage / "roteiro.json").write_text('{"ok": true}', encoding="utf-8")
    cache = data / "cache"
    (cache / "thumbs").mkdir(parents=True)
    (cache / "thumbs" / "a.jpg").write_bytes(b"jpg")
    (cache / "tmp.bin").write_bytes(b"bin")
    storage_before = _tree_hashes(data / "storage")

    paths = _paths_for(data)
    ensure_folders(paths)
    result = clear_cache(paths.cache, data)

    assert result.status is Status.FIXED
    assert list(cache.iterdir()) == []
    assert _tree_hashes(data / "storage") == storage_before


def test_missing_folders_are_recreated(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    paths = _paths_for(data)

    result = ensure_folders(paths)

    assert result.status is Status.FIXED
    for folder in (paths.storage, paths.exports, paths.backups, paths.cache, paths.logs):
        assert folder.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="_fake_tool é um shell script (POSIX)")
def test_ffmpeg_that_runs_is_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FFMPEG_PATH", str(_fake_tool(tmp_path / "ffmpeg", 0)))
    monkeypatch.setenv("FFPROBE_PATH", str(_fake_tool(tmp_path / "ffprobe", 0)))

    assert check_ffmpeg().status is Status.OK


@pytest.mark.skipif(os.name == "nt", reason="_fake_tool é um shell script (POSIX)")
def test_ffmpeg_missing_is_attention(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FFMPEG_PATH", str(tmp_path / "nao-existe"))
    monkeypatch.setenv("FFPROBE_PATH", str(_fake_tool(tmp_path / "ffprobe", 0)))

    assert check_ffmpeg().status is Status.ATTENTION


@pytest.mark.skipif(os.name == "nt", reason="_fake_tool é um shell script (POSIX)")
def test_ffmpeg_that_fails_version_is_attention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FFMPEG_PATH", str(_fake_tool(tmp_path / "ffmpeg", 3)))
    monkeypatch.setenv("FFPROBE_PATH", str(_fake_tool(tmp_path / "ffprobe", 0)))

    assert check_ffmpeg().status is Status.ATTENTION


def test_cache_that_is_a_link_is_refused_and_target_kept(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    try:
        (data / "cache").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("criar link simbólico exige privilégio no Windows (WinError 1314)")

    result = clear_cache(data / "cache", data)

    assert result.status is Status.ATTENTION
    assert (outside / "keep.txt").exists()
