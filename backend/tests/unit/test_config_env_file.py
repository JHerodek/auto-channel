"""Um `.env` na pasta atual não pode mudar a segurança do app instalado (F2-T04, achado M2)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from autochannel.config import get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _planted_env(folder: Path) -> None:
    (folder / ".env").write_text(
        "AUTOCHANNEL_DEV_ORIGINS=https://evil.com\nAUTOCHANNEL_EXTRA_HOSTS=evil.com:80\n",
        encoding="utf-8",
    )


def test_the_desktop_profile_ignores_a_dotenv_in_the_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _planted_env(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEPLOY_PROFILE", "desktop")
    monkeypatch.delenv("AUTOCHANNEL_DEV_ORIGINS", raising=False)
    monkeypatch.delenv("AUTOCHANNEL_EXTRA_HOSTS", raising=False)

    settings = get_settings()

    assert settings.dev_origins == ""
    assert settings.extra_hosts == ""


def test_the_dev_profile_still_reads_the_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _planted_env(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEPLOY_PROFILE", "dev")
    monkeypatch.delenv("AUTOCHANNEL_DEV_ORIGINS", raising=False)

    assert get_settings().dev_origins == "https://evil.com"


def test_without_a_profile_in_the_environment_the_dotenv_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # O desenvolvedor define DEPLOY_PROFILE=dev dentro do .env: sem a variável no ambiente,
    # o arquivo continua valendo (só o Electron define DEPLOY_PROFILE=desktop no ambiente).
    (tmp_path / ".env").write_text("DEPLOY_PROFILE=dev\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEPLOY_PROFILE", raising=False)

    assert get_settings().deploy_profile == "dev"
