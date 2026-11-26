"""Configuração do agente pela CLI (F6-T05, passo 5): URL HTTPS e segredos por arquivo."""

import base64
from pathlib import Path

import pytest

from autochannel.agent.config import AgentConfigError, check_base_url, load_agent_config

TOKEN = "acag_" + "t" * 43  # token de teste, inventado
KEY = bytes(range(32))


def _files(tmp_path: Path, token: str = TOKEN, key: bytes = KEY) -> tuple[Path, Path]:
    token_file = tmp_path / "agent.token"
    key_file = tmp_path / "agent.key"
    token_file.write_text(token + "\n", encoding="utf-8")
    key_file.write_text(base64.b64encode(key).decode("ascii"), encoding="utf-8")
    return token_file, key_file


def test_https_panel_url_is_accepted_and_trailing_slash_dropped() -> None:
    assert check_base_url("https://painel.exemplo.com/") == "https://painel.exemplo.com"


@pytest.mark.parametrize(
    "url",
    ["http://painel.exemplo.com", "ftp://painel.exemplo.com", "https://", "painel.exemplo.com"],
)
def test_remote_or_odd_urls_are_refused(url: str) -> None:
    with pytest.raises(AgentConfigError, match=r"HTTPS"):
        check_base_url(url)


def test_loopback_http_is_allowed_only_for_local_development() -> None:
    assert check_base_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"


def test_loads_token_and_key_from_files(tmp_path: Path) -> None:
    token_file, key_file = _files(tmp_path)
    config = load_agent_config("https://painel.exemplo.com", token_file, key_file)
    assert config.token == TOKEN
    assert config.signing_key == KEY
    assert config.base_url == "https://painel.exemplo.com"


def test_repr_never_shows_the_token_or_the_key(tmp_path: Path) -> None:
    token_file, key_file = _files(tmp_path)
    config = load_agent_config("https://painel.exemplo.com", token_file, key_file)
    shown = repr(config)
    assert TOKEN not in shown
    assert base64.b64encode(KEY).decode("ascii") not in shown


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    _, key_file = _files(tmp_path)
    missing = tmp_path / "nao-existe.token"
    with pytest.raises(AgentConfigError, match=r"nao-existe\.token"):
        load_agent_config("https://painel.exemplo.com", missing, key_file)


def test_token_without_agent_prefix_is_refused(tmp_path: Path) -> None:
    token_file, key_file = _files(tmp_path, token="xxxx_" + "t" * 43)
    with pytest.raises(AgentConfigError, match=r"token de agente"):
        load_agent_config("https://painel.exemplo.com", token_file, key_file)


def test_key_must_be_base64_of_32_bytes(tmp_path: Path) -> None:
    token_file, key_file = _files(tmp_path)
    key_file.write_text("nao-e-base64!!", encoding="utf-8")
    with pytest.raises(AgentConfigError, match=r"base64"):
        load_agent_config("https://painel.exemplo.com", token_file, key_file)

    short = base64.b64encode(b"x" * 16).decode("ascii")
    key_file.write_text(short, encoding="utf-8")
    with pytest.raises(AgentConfigError, match=r"32 bytes"):
        load_agent_config("https://painel.exemplo.com", token_file, key_file)
