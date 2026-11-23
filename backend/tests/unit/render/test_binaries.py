import os
from pathlib import Path

import pytest

from autochannel.domain.errors import DomainError
from autochannel.render.ffmpeg.binaries import (
    ffmpeg_lock,
    ffmpeg_path,
    ffmpeg_version,
    ffprobe_path,
)


def test_env_var_to_missing_file_is_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FFMPEG_PATH", str(tmp_path / "nao-existe" / "ffmpeg"))
    with pytest.raises(DomainError) as info:
        ffmpeg_path()
    assert info.value.code == "render.ffmpeg_missing"
    assert "fetch-ffmpeg" in (info.value.detail or "")


def test_version_comes_from_the_lock() -> None:
    assert ffmpeg_version() == "8.1.3"


def test_frozen_app_reads_the_lock_from_the_bundle_without_the_repo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Regressão: no pacote (PyInstaller) não há raiz do repositório; o lock vem em `_MEIPASS`.
    (tmp_path / "ffmpeg.lock").write_text('{"version": "9.9.9"}', encoding="utf-8")
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr("autochannel.render.ffmpeg.binaries._repo_root", lambda: None)
    ffmpeg_lock.cache_clear()
    try:
        assert ffmpeg_version() == "9.9.9"
    finally:
        ffmpeg_lock.cache_clear()


def _fake_binary(folder: Path, name: str = "ffmpeg") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    # No Windows o código procura `<nome>.exe`.
    path = folder / (f"{name}.exe" if os.name == "nt" else name)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    return path


def _frozen_layout(monkeypatch: pytest.MonkeyPatch, root: Path) -> Path:
    """Simula o executável congelado em `<root>/backend/autochannel-server`."""
    executable = _fake_binary(root / "backend", "autochannel-server")
    monkeypatch.setattr("sys.executable", str(executable))
    monkeypatch.setattr("sys.frozen", True, raising=False)
    return executable


def test_env_var_wins_over_the_bundled_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _frozen_layout(monkeypatch, tmp_path)
    bundled = _fake_binary(tmp_path / "ffmpeg" / "bin")
    override = _fake_binary(tmp_path / "outro", "ffmpeg-custom")
    monkeypatch.setenv("FFMPEG_PATH", str(override))

    assert ffmpeg_path() == override
    assert override != bundled


def test_frozen_app_finds_the_ffmpeg_next_to_the_executable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("FFMPEG_PATH", raising=False)
    _frozen_layout(monkeypatch, tmp_path)
    bundled = _fake_binary(tmp_path / "ffmpeg" / "bin")

    assert ffmpeg_path() == bundled


def test_bundled_lookup_only_applies_to_the_frozen_app(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("FFMPEG_PATH", raising=False)
    executable = _fake_binary(tmp_path / "backend", "python")
    monkeypatch.setattr("sys.executable", str(executable))
    monkeypatch.setattr("sys.frozen", False, raising=False)
    monkeypatch.setattr("autochannel.render.ffmpeg.binaries._repo_root", lambda: None)
    _fake_binary(tmp_path / "ffmpeg" / "bin")

    with pytest.raises(DomainError) as info:
        ffmpeg_path()
    assert info.value.code == "render.ffmpeg_missing"


def test_ffprobe_is_found_the_same_way(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("FFPROBE_PATH", raising=False)
    _frozen_layout(monkeypatch, tmp_path)
    bundled = _fake_binary(tmp_path / "ffmpeg" / "bin", "ffprobe")

    assert ffprobe_path() == bundled
