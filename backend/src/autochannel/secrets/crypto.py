"""Cifra em envelope AES-256-GCM (ADR-012, ARQUITETURA §6): DEK por segredo, cifrada pela KEK."""

from dataclasses import dataclass
from os import urandom

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from autochannel.secrets.errors import SecretsError

NONCE_SIZE = 12


@dataclass(frozen=True)
class Envelope:
    encrypted_payload: bytes  # nonce(12) + ciphertext do segredo, cifrado com a DEK
    encrypted_dek: bytes  # nonce(12) + DEK cifrada com a KEK
    key_version: int


def encrypt(plaintext: bytes, kek: bytes, aad: bytes, key_version: int = 1) -> Envelope:
    """`aad` liga o segredo ao contexto (escopo e provedor); trocá-lo invalida a decifra."""
    dek = AESGCM.generate_key(bit_length=256)
    nonce_payload = urandom(NONCE_SIZE)
    nonce_dek = urandom(NONCE_SIZE)
    payload = nonce_payload + AESGCM(dek).encrypt(nonce_payload, plaintext, aad)
    wrapped = nonce_dek + AESGCM(kek).encrypt(nonce_dek, dek, aad)
    return Envelope(encrypted_payload=payload, encrypted_dek=wrapped, key_version=key_version)


def decrypt(envelope: Envelope, kek: bytes, aad: bytes) -> bytes:
    try:
        dek_nonce, dek_ct = envelope.encrypted_dek[:NONCE_SIZE], envelope.encrypted_dek[NONCE_SIZE:]
        dek = AESGCM(kek).decrypt(dek_nonce, dek_ct, aad)
        pay_nonce = envelope.encrypted_payload[:NONCE_SIZE]
        pay_ct = envelope.encrypted_payload[NONCE_SIZE:]
        return AESGCM(dek).decrypt(pay_nonce, pay_ct, aad)
    except (
        InvalidTag,
        ValueError,
    ) as exc:  # ValueError: envelope truncado ou KEK de tamanho errado
        raise SecretsError(
            "secrets.decrypt_failed", "Não foi possível decifrar a credencial."
        ) from exc
