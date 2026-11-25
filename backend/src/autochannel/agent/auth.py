"""Tokens dos agentes de render (F6-T01a).

O token aparece uma única vez; o banco guarda só o hash.
"""

import base64
import hashlib
import hmac
import secrets
import uuid
from typing import Final

from autochannel.secrets.crypto import Envelope, decrypt, encrypt
from autochannel.secrets.kek import KekProvider

# Prefixo público do token (não é segredo); nomeado para não parecer senha.
AGENT_TOKEN_PREFIX: Final = "acag_"  # noqa: S105


def hash_agent_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_agent_token() -> tuple[str, str]:
    """Devolve `(token, hash)`. Só o hash pode ir para o banco."""
    token = AGENT_TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, hash_agent_token(token)


def token_matches(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_agent_token(token), token_hash)


def new_signing_key() -> bytes:
    """Chave HMAC de 32 bytes do agente (mostrada uma única vez, em base64)."""
    return secrets.token_bytes(32)


def signing_key_b64(key: bytes) -> str:
    return base64.b64encode(key).decode("ascii")


def _aad(agent_id: uuid.UUID) -> bytes:
    return b"agent:" + str(agent_id).encode("ascii")


def seal_signing_key(key: bytes, agent_id: uuid.UUID, kek: KekProvider) -> Envelope:
    """Cifra a chave com o envelope da F0-T11; o `aad` liga o segredo ao agente."""
    return encrypt(key, kek.get(1), _aad(agent_id), key_version=1)


def open_signing_key(enc: bytes, dek: bytes, agent_id: uuid.UUID, kek: KekProvider) -> bytes:
    """Decifra a chave de assinatura de um agente (uso interno: complete/fail)."""
    envelope = Envelope(encrypted_payload=enc, encrypted_dek=dek, key_version=1)
    return decrypt(envelope, kek.get(1), _aad(agent_id))
