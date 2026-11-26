import pytest

from autochannel import cli


def test_reset_login_is_refused_in_hybrid(monkeypatch: pytest.MonkeyPatch) -> None:
    from autochannel.config import Settings

    monkeypatch.setattr(
        cli, "get_settings", lambda: Settings(_env_file=None, deploy_profile="hybrid")
    )
    with pytest.raises(SystemExit) as info:
        cli.main(["reset-login"])
    assert info.value.code == 2


def test_agent_run_without_token_file_is_usage_error() -> None:
    with pytest.raises(SystemExit):
        cli.main(["agent", "run", "--url", "https://painel.test"])


def test_agent_run_with_missing_secret_file_is_clear_error(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(SystemExit, match="não encontrado"):
        cli.main([
            "agent", "run", "--url", "https://painel.test",
            "--token-file", str(tmp_path / "no-token"),
            "--signing-key-file", str(tmp_path / "no-key"),
        ])  # fmt: skip
