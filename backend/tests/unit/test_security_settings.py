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
