"""Arquivos do perfil hybrid na EC2 (F6-T05, passo 3): Caddy, unidade systemd e modelo do ambiente.

Lê os arquivos como texto. Não roda o Caddy (sem binário nem rede aqui): a validação de sintaxe
do Caddy é o `caddy validate` do README, ação local. Estes testes travam as regras de segurança:
só 80 e 443 expostos, nada de bind em 0.0.0.0, nenhum segredo nos modelos e o app sem privilégios.
"""

import re
from pathlib import Path

import pytest

HYBRID_DIR = Path(__file__).resolve().parents[4] / "infra" / "hybrid"
PORT_RE = re.compile(r":(\d{2,5})\b")


def _read(name: str) -> str:
    return (HYBRID_DIR / name).read_text(encoding="utf-8")


def _active_lines(text: str) -> list[str]:
    """Linhas sem comentários (`#`) nem linhas vazias."""
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_caddy_terminates_https_and_proxies_only_to_loopback() -> None:
    caddy = _read("Caddyfile")
    assert "{$AC_DOMAIN} {" in caddy
    assert "reverse_proxy 127.0.0.1:8000" in caddy
    assert "flush_interval -1" in caddy  # SSE sem buffer
    assert "0.0.0.0" not in caddy  # noqa: S104 (texto, não bind)


def test_caddy_admin_api_is_off_so_no_extra_port_opens() -> None:
    caddy = _read("Caddyfile")
    assert "admin off" in caddy
    assert ":2019" not in caddy


def test_caddy_publishes_no_port_but_80_and_443_in_its_site_address() -> None:
    caddy = _read("Caddyfile")
    # Endereços de site ficam na coluna zero; diretivas são indentadas.
    site_lines = [line for line in caddy.splitlines() if line and not line[0].isspace()]
    site_lines = [line for line in site_lines if line.endswith("{") and not line.startswith("#")]
    assert site_lines, "nenhum endereço de site encontrado"
    for line in site_lines:
        if line.startswith("{$AC_DOMAIN}"):
            assert not re.search(r":\d+", line), f"endereço de site com porta: {line}"
    active = "\n".join(_active_lines(caddy))
    ports = {int(match) for match in PORT_RE.findall(active)}
    assert ports <= {8000}, f"porta inesperada no Caddyfile: {ports - {8000}}"


def test_caddy_sets_hardening_headers_and_hides_server() -> None:
    caddy = _read("Caddyfile")
    assert 'Strict-Transport-Security "max-age=31536000"' in caddy
    assert '"nosniff"' in caddy
    assert "-Server" in caddy


def test_compression_is_only_on_static_files_not_on_the_api() -> None:
    caddy = _read("Caddyfile")
    api_block = caddy[caddy.index("handle /api/*") : caddy.index("handle {\n")]
    assert "encode" not in api_block


def test_service_runs_unprivileged_with_hardening() -> None:
    unit = _read("autochannel.service")
    for line in (
        "User=autochannel",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "ReadWritePaths=/var/lib/autochannel",
        "EnvironmentFile=/etc/autochannel.env",
        "Restart=always",
        "WorkingDirectory=/var/lib/autochannel",
    ):
        assert line in unit, line
    assert "ExecStart=/opt/autochannel/venv/bin/autochannel serve --port 8000" in unit
    assert "User=root" not in unit


def test_env_example_has_no_secret_values() -> None:
    env = _read("autochannel.env.example")
    values = dict(line.split("=", 1) for line in _active_lines(env) if "=" in line)
    assert values["DEPLOY_PROFILE"] == "hybrid"
    assert values["STORAGE_BACKEND"] == "local"
    assert "APP_MASTER_KEY" not in values
    assert "AUTOCHANNEL_SETUP_TOKEN" not in values
    assert "AUTOCHANNEL_INSTANCE_TOKEN" not in values
    assert "AUTOCHANNEL_PUBLIC_HOST" in values


@pytest.mark.parametrize("name", ["Caddyfile", "autochannel.service", "autochannel.env.example"])
def test_files_have_no_key_material(name: str) -> None:
    text = _read(name)
    assert "BEGIN" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
