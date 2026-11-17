from pathlib import Path

import pytest

from autochannel.config import Settings


def test_default_profile_is_desktop_so_token_is_not_logged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DEPLOY_PROFILE", raising=False)
    monkeypatch.chdir(tmp_path)  # sem .env no diretório de trabalho

    assert Settings().deploy_profile == "desktop"
