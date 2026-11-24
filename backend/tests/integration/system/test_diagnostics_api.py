"""Diagnóstico somente leitura (F2-T12, passo 1)."""

import hashlib
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from autochannel.config import installation_paths
from autochannel.db.migrate import upgrade_to_head
from autochannel.repair import diagnostics
from autochannel.repair.report import Status


def _tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _healthy_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    data.mkdir()
    upgrade_to_head(f"sqlite+aiosqlite:///{(data / 'autochannel.db').as_posix()}")
    (data / "storage").mkdir()
    tool = tmp_path / "bin-ffmpeg"
    tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    tool.chmod(0o755)
    monkeypatch.setenv("FFMPEG_PATH", str(tool))
    monkeypatch.setenv("FFPROBE_PATH", str(tool))
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: SimpleNamespace(free=50 * 1024**3))
    return data


@pytest.mark.skipif(os.name == "nt", reason="_healthy_install usa fake de FFmpeg em shell (POSIX)")
def test_healthy_install_is_all_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _healthy_install(tmp_path, monkeypatch)

    results = diagnostics.run_diagnostics(installation_paths(data))

    assert [r.status for r in results] == [Status.OK] * len(results)


def test_missing_ffmpeg_is_one_attention_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _healthy_install(tmp_path, monkeypatch)
    monkeypatch.setenv("FFMPEG_PATH", str(tmp_path / "nao-existe"))

    results = diagnostics.run_diagnostics(installation_paths(data))

    attention = [r for r in results if r.status is Status.ATTENTION]
    assert [r.step for r in attention] == ["FFmpeg"]


def test_diagnostics_never_change_the_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _healthy_install(tmp_path, monkeypatch)
    (data / "render.tmp").write_bytes(b"temporario")
    (data / "autochannel.pid").write_text("999999\n", encoding="utf-8")
    before = _tree(data)

    diagnostics.run_diagnostics(installation_paths(data))

    assert _tree(data) == before
