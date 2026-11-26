"""Token e chave de assinatura do Render Agent (F6-T01a/T01b).

O token é mostrado uma única vez, na criação. No banco fica só o hash SHA-256.
"""

import hashlib
import secrets
import uuid
from typing import Final

from autochannel.secrets.crypto import Envelope, decrypt, encrypt

TOKEN_PREFIX: Final = "acag_"  # noqa: S105 - prefixo público, não é segredo


def new_agent_token() -> tuple[str, str]:
    """Devolve `(token, token_hash)`. O token nunca deve ser gravado nem registrado em log."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


SIGNING_KEY_BYTES: Final = 32


def new_signing_key() -> bytes:
    return secrets.token_bytes(SIGNING_KEY_BYTES)


def _signing_aad(agent_id: uuid.UUID) -> bytes:
    return b"agent:" + str(agent_id).encode()


def seal_signing_key(agent_id: uuid.UUID, key: bytes, kek: bytes) -> tuple[bytes, bytes]:
    """Cifra a chave em envelope AES-GCM (F0-T11). Devolve `(payload_enc, dek_enc)`."""
    envelope = encrypt(key, kek, _signing_aad(agent_id))
    return envelope.encrypted_payload, envelope.encrypted_dek


def open_signing_key(agent_id: uuid.UUID, enc: bytes, dek: bytes, kek: bytes) -> bytes:
    return decrypt(
        Envelope(encrypted_payload=enc, encrypted_dek=dek, key_version=1),
        kek,
        _signing_aad(agent_id),
    )
