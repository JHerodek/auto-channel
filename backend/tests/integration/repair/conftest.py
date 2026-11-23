import os
from pathlib import Path

import pytest

from autochannel.db.migrate import upgrade_to_head


def _fake_tool(path: Path) -> Path:
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def fake_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FFmpeg de mentira que responde a `-version`: o reparo testa só o que é do app."""
    if os.name == "nt":
        pytest.skip("fakes são scripts de shell (POSIX)")
    monkeypatch.setenv("FFMPEG_PATH", str(_fake_tool(tmp_path / "bin-ffmpeg")))
    monkeypatch.setenv("FFPROBE_PATH", str(_fake_tool(tmp_path / "bin-ffprobe")))


@pytest.fixture
def install_dir(tmp_path: Path) -> Path:
    """Instalação nova e migrada, com um arquivo em storage e um item de cache."""
    data = tmp_path / "data"
    (data / "storage" / "projeto-1").mkdir(parents=True)
    (data / "storage" / "projeto-1" / "video.mp4").write_bytes(b"video" * 500)
    (data / "cache").mkdir()
    (data / "cache" / "thumb.jpg").write_bytes(b"jpg")
    upgrade_to_head(f"sqlite+aiosqlite:///{(data / 'autochannel.db').as_posix()}")
    return data
