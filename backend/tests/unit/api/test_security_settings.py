import pytest

from autochannel.api.security import build_security_settings

LONG_TOKEN = "t" * 40
SHORT_TOKEN = "curto"  # noqa: S105 (valor de teste)


def test_instance_token_from_env_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOCHANNEL_INSTANCE_TOKEN", LONG_TOKEN)

    cfg = build_security_settings(8000, deploy_profile="desktop")

    assert cfg.token == LONG_TOKEN


def test_instance_token_is_generated_without_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTOCHANNEL_INSTANCE_TOKEN", raising=False)

    cfg = build_security_settings(8000, deploy_profile="desktop")

    assert len(cfg.token) >= 43


def test_short_instance_token_is_refused_outside_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOCHANNEL_INSTANCE_TOKEN", SHORT_TOKEN)

    with pytest.raises(SystemExit, match="32 caracteres"):
        build_security_settings(8000, deploy_profile="desktop")


def test_short_instance_token_is_accepted_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOCHANNEL_INSTANCE_TOKEN", SHORT_TOKEN)

    cfg = build_security_settings(8000, deploy_profile="dev")

    assert cfg.token == SHORT_TOKEN
