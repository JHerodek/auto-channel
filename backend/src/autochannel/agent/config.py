"""Configuração do agente de render pela CLI e pelo desktop em modo agente (F6-T05, passo 5).

O token e a chave de assinatura são lidos de **arquivos**, nunca de argumentos de linha de comando
(eles aparecem na lista de processos). A URL precisa ser HTTPS, salvo loopback em desenvolvimento.
"""

import base64
import binascii
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from autochannel.agent.auth import AGENT_TOKEN_PREFIX

SIGNING_KEY_BYTES = 32
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})


class AgentConfigError(Exception):
    """Configuração do agente inválida. A mensagem vai ao usuário, sem segredo."""


@dataclass(frozen=True)
class AgentConfig:
    base_url: str
    token: str
    signing_key: bytes

    def __repr__(self) -> str:  # nunca mostra o token nem a chave em log ou traceback
        return f"AgentConfig(base_url={self.base_url!r}, token=<oculto>, signing_key=<oculto>)"


def check_base_url(url: str) -> str:
    """HTTPS obrigatório. HTTP só para loopback (desenvolvimento local)."""
    parts = urlsplit(url.strip())
    if parts.scheme == "https" and parts.hostname:
        return url.strip().rstrip("/")
    if parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS:
        return url.strip().rstrip("/")
    raise AgentConfigError(
        "A URL do painel precisa ser HTTPS (ex.: https://painel.exemplo.com). "
        "HTTP só é aceito para 127.0.0.1 ou localhost."
    )


def _read_secret_file(path: Path, label: str) -> str:
    if not path.is_file():
        raise AgentConfigError(f"Arquivo de {label} não encontrado: {path}")
    return path.read_text(encoding="utf-8").strip()


def load_agent_config(url: str, token_file: Path, signing_key_file: Path) -> AgentConfig:
    base_url = check_base_url(url)
    token = _read_secret_file(token_file, "token")
    if not token.startswith(AGENT_TOKEN_PREFIX) or len(token) < 40:
        raise AgentConfigError("O arquivo do token não traz um token de agente válido (acag_...).")
    encoded = _read_secret_file(signing_key_file, "chave de assinatura")
    try:
        key = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise AgentConfigError("A chave de assinatura não está em base64 válido.") from error
    if len(key) != SIGNING_KEY_BYTES:
        raise AgentConfigError(f"A chave de assinatura precisa ter {SIGNING_KEY_BYTES} bytes.")
    return AgentConfig(base_url=base_url, token=token, signing_key=key)
