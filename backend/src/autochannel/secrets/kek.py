"""Provedores da KEK (chave que cifra as DEKs). Dev: ambiente; desktop: safeStorage (F2-T05)."""

import base64
import binascii
from typing import Protocol

from autochannel.secrets.errors import SecretsError

KEK_BYTES = 32
GENERATE_HINT = (
    'Gere uma com: python -c "import secrets,base64; '
    'print(base64.b64encode(secrets.token_bytes(32)).decode())"'
)


class KekProvider(Protocol):
    def get(self, version: int) -> bytes: ...


class EnvKekProvider:
    """KEK em base64 vinda de `APP_MASTER_KEY`: exatamente 32 bytes."""

    def __init__(self, b64_key: str) -> None:
        if not b64_key:
            raise SecretsError(
                "secrets.missing_master_key",
                f"APP_MASTER_KEY não está definida. {GENERATE_HINT}",
            )
        try:
            key = base64.b64decode(b64_key, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SecretsError(
                "secrets.invalid_master_key", f"APP_MASTER_KEY não é base64. {GENERATE_HINT}"
            ) from exc
        if len(key) != KEK_BYTES:
            raise SecretsError(
                "secrets.invalid_master_key",
                f"APP_MASTER_KEY precisa ter 32 bytes; recebeu {len(key)}. {GENERATE_HINT}",
            )
        self._key = key

    def get(self, version: int) -> bytes:
        if version != 1:
            raise SecretsError("secrets.unknown_key_version", "Versão de KEK desconhecida.")
        return self._key


class StaticKekProvider:
    """Só para testes."""

    def __init__(self, key: bytes) -> None:
        self._key = key

    def get(self, version: int) -> bytes:
        return self._key


class _MissingKekProvider:
    """Usado quando `APP_MASTER_KEY` não está definida: a API sobe, mas não cifra."""

    def get(self, version: int) -> bytes:
        raise SecretsError(
            "secrets.missing_master_key",
            f"APP_MASTER_KEY não está definida. {GENERATE_HINT}",
        )


def kek_from_env(b64_key: str) -> KekProvider:
    if not b64_key:
        return _MissingKekProvider()
    return EnvKekProvider(b64_key)
