"""CLI `autochannel agent run` (F6-T05, passo 5): uso, arquivos ausentes e códigos de saída."""

import base64
from pathlib import Path

import pytest

from autochannel import cli
from autochannel.agent.service import AgentFatalError

TOKEN = "acag_" + "t" * 43  # token de teste, inventado


def _secret_files(tmp_path: Path) -> tuple[Path, Path]:
    token_file = tmp_path / "agent.token"
    key_file = tmp_path / "agent.key"
    token_file.write_text(TOKEN, encoding="utf-8")
    key_file.write_text(base64.b64encode(bytes(32)).decode("ascii"), encoding="utf-8")
    return token_file, key_file


def test_agent_run_without_token_file_is_a_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as usage:
        cli.main(["agent", "run", "--url", "https://painel.exemplo.com"])
    assert usage.value.code == 2
    assert "--token-file" in capsys.readouterr().err


def test_missing_file_is_a_clear_error_with_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, key_file = _secret_files(tmp_path)
    code = cli.main(
        [
            "agent",
            "run",
            "--url",
            "https://painel.exemplo.com",
            "--token-file",
            str(tmp_path / "sumiu.token"),
            "--signing-key-file",
            str(key_file),
        ]
    )
    assert code == 2
    assert "sumiu.token" in capsys.readouterr().err


def test_remote_http_url_is_refused_before_any_connection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    token_file, key_file = _secret_files(tmp_path)

    async def must_not_run(*_: object) -> None:
        raise AssertionError("não deveria conectar")

    monkeypatch.setattr(cli, "_run_agent", must_not_run)
    code = cli.main(
        [
            "agent",
            "run",
            "--url",
            "http://painel.exemplo.com",
            "--token-file",
            str(token_file),
            "--signing-key-file",
            str(key_file),
        ]
    )
    assert code == 2
    assert "HTTPS" in capsys.readouterr().err


def test_revoked_agent_exits_3_and_says_to_create_another(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    token_file, key_file = _secret_files(tmp_path)

    async def revoked(*_: object) -> None:
        raise AgentFatalError("token do agente recusado (agent.revoked)")

    monkeypatch.setattr(cli, "_run_agent", revoked)
    code = cli.main(
        [
            "agent",
            "run",
            "--url",
            "https://painel.exemplo.com",
            "--token-file",
            str(token_file),
            "--signing-key-file",
            str(key_file),
        ]
    )
    assert code == 3
    err = capsys.readouterr().err
    assert "agent.revoked" in err
    assert TOKEN not in err
