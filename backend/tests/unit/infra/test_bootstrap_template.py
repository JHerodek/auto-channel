"""Template de boot da EC2 (F6-T05, passo 4): renderiza com valores falsos e confere as regras.

O OpenTofu não roda aqui (o registro de providers está bloqueado), então o teste faz o trabalho
do `templatefile`: troca as chaves `${nome}` pelos valores, roda `bash -n` no resultado e confere
que as chaves passadas em ec2.tf são exatamente as que o template usa.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
TEMPLATE = REPO / "infra" / "aws" / "files" / "bootstrap.sh"
EC2_TF = REPO / "infra" / "aws" / "ec2.tf"
PLACEHOLDER = re.compile(r"\$\{([a-z0-9_]+)\}")
FAKE_VALUES = {
    "caddy_url": "https://example.invalid/caddy.tar.gz",
    "caddy_sha256": "0" * 64,
    "litestream_url": "https://example.invalid/litestream.tar.gz",
    "litestream_sha256": "1" * 64,
    "bucket_name": "auto-channel-000000000000",
    "region": "us-east-1",
    "public_domain": "painel.teste.local",
    "caddyfile": "{$AC_DOMAIN} {\n\treverse_proxy 127.0.0.1:8000\n}",
    "litestream_config": "dbs:\n  - path: /var/lib/autochannel/data/autochannel.db\n",
    "autochannel_unit": "[Service]\nExecStart=/opt/autochannel/venv/bin/autochannel serve\n",
}


def _render(template: str) -> str:
    """Substitui só as chaves conhecidas, como o templatefile faria."""
    out = template
    for key, value in FAKE_VALUES.items():
        out = out.replace("${" + key + "}", value)
    return out


def _templatefile_keys() -> set[str]:
    text = EC2_TF.read_text(encoding="utf-8")
    block = text[text.index('templatefile("${path.module}/files/bootstrap.sh"') :]
    block = block[: block.index("})")]
    return set(re.findall(r"^\s+([a-z0-9_]+)\s+=", block, flags=re.MULTILINE))


def test_ec2_passes_exactly_the_placeholders_the_template_uses() -> None:
    used = set(PLACEHOLDER.findall(TEMPLATE.read_text(encoding="utf-8")))
    assert used == _templatefile_keys()
    assert used == set(FAKE_VALUES)


def test_rendered_script_is_valid_bash() -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash indisponível neste sistema")
    rendered = _render(TEMPLATE.read_text(encoding="utf-8"))
    # Só lê o texto renderizado pela entrada padrão: nada é executado.
    result = subprocess.run(  # noqa: S603
        [bash, "-n"], input=rendered, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_no_placeholder_survives_except_the_litestream_env_expansion() -> None:
    """`${LITESTREAM_BUCKET}` é do Litestream (vem do ambiente), não do Terraform."""
    rendered = _render(TEMPLATE.read_text(encoding="utf-8"))
    leftovers = set(PLACEHOLDER.findall(rendered))
    assert leftovers == set()
    assert "${LITESTREAM_BUCKET}" not in TEMPLATE.read_text(encoding="utf-8")


def test_bash_sources_never_use_the_braced_form() -> None:
    """Fora das chaves do Terraform, o bash usa `$VAR`: `${` no template seria interpolado."""
    text = TEMPLATE.read_text(encoding="utf-8")
    braced = [m for m in re.findall(r"\$\{[^}]*\}", text) if not PLACEHOLDER.fullmatch(m)]
    assert braced == []


def test_secrets_come_from_ssm_and_the_template_has_none() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "aws ssm get-parameter" in text
    assert "--with-decryption" in text
    assert "/auto-channel/app-master-key" in text
    assert "/auto-channel/setup-token" in text
    assert "install -m 0600" in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    assert "BEGIN" not in text


def test_binaries_are_downloaded_over_https_and_checked_before_install() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "--proto '=https'" in text
    assert "sha256sum -c" in text
    assert text.index("sha256sum -c") < text.index('install -m 0755 "$work/caddy/caddy"')
    assert text.index("sha256sum -c") < text.index('install -m 0755 "$work/litestream/litestream"')


@pytest.mark.parametrize("name", ["caddy", "litestream"])
def test_missing_pin_stops_before_any_download(name: str) -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert f'need_pinned "${name.upper()}_URL"' in text


def test_caddy_gets_only_its_domain_not_the_app_secrets() -> None:
    """O processo do Caddy não pode herdar a chave do cofre nem o token de configuração."""
    text = TEMPLATE.read_text(encoding="utf-8")
    unit = re.search(r"<<'UNIT_CADDY'\n(.*?)\nUNIT_CADDY", text, flags=re.DOTALL)
    assert unit is not None
    assert "EnvironmentFile=/etc/caddy.env" in unit.group(1)
    assert "/etc/autochannel.env" not in unit.group(1)
