from pathlib import Path

import pytest

from autochannel.domain.errors import DomainError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffmpeg_version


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
