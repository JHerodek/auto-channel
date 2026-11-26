import pytest

from autochannel.api.security import build_security_settings


def test_hosts_include_extra_hosts_from_env_list() -> None:
    cfg = build_security_settings(8000, "app:8000")

    assert "127.0.0.1:8000" in cfg.allowed_hosts
    assert "localhost:8000" in cfg.allowed_hosts
    assert "app:8000" in cfg.allowed_hosts


def test_origins_include_dev_origins() -> None:
    cfg = build_security_settings(8000, dev_origins="http://127.0.0.1:5173, http://localhost:5173")

    assert "http://127.0.0.1:8000" in cfg.allowed_origins
    assert "http://127.0.0.1:5173" in cfg.allowed_origins
    assert "http://localhost:5173" in cfg.allowed_origins


def test_each_instance_gets_a_new_token() -> None:
    first = build_security_settings(8000)
    second = build_security_settings(8000)

    assert first.token != second.token
    assert len(first.token) >= 43  # 32 bytes em base64url


def test_hybrid_serves_only_the_public_https_host_and_needs_no_instance_token() -> None:
    cfg = build_security_settings(8000, deploy_profile="hybrid", public_host="painel.teste.local")
    assert cfg.allowed_hosts == ("painel.teste.local",)
    assert cfg.allowed_origins == ("https://painel.teste.local",)
    assert cfg.require_token is False


def test_hybrid_ignores_the_dev_extra_hosts_and_origins() -> None:
    cfg = build_security_settings(
        8000,
        extra_hosts="intruso.local:8000",
        dev_origins="http://localhost:5173",
        deploy_profile="hybrid",
        public_host="painel.teste.local",
    )
    assert "intruso.local:8000" not in cfg.allowed_hosts
    assert "http://localhost:5173" not in cfg.allowed_origins


@pytest.mark.parametrize(
    "bad_host",
    [
        "",
        "https://painel.teste.local",
        "painel.teste.local:443",
        "painel.teste.local/x",
        "Painel.X",
    ],
)
def test_hybrid_refuses_a_public_host_that_is_not_a_bare_name(bad_host: str) -> None:
    with pytest.raises(SystemExit, match="AUTOCHANNEL_PUBLIC_HOST"):
        build_security_settings(8000, deploy_profile="hybrid", public_host=bad_host)


def test_desktop_and_dev_keep_the_instance_token_rule() -> None:
    for profile in ("desktop", "dev"):
        cfg = build_security_settings(8000, deploy_profile=profile)
        assert cfg.require_token is True
        assert "127.0.0.1:8000" in cfg.allowed_hosts
