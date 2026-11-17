import os

import pytest

from autochannel.secrets.crypto import decrypt, encrypt
from autochannel.secrets.errors import SecretsError


def _kek() -> bytes:
    return os.urandom(32)


def test_round_trip_returns_plaintext() -> None:
    kek = _kek()
    env = encrypt(b"test-key-0000", kek, aad=b"gemini:global:")

    assert decrypt(env, kek, aad=b"gemini:global:") == b"test-key-0000"


def test_wrong_kek_fails() -> None:
    env = encrypt(b"test-key-0000", _kek(), aad=b"x")

    with pytest.raises(SecretsError) as info:
        decrypt(env, _kek(), aad=b"x")
    assert info.value.code == "secrets.decrypt_failed"


def test_different_aad_fails() -> None:
    kek = _kek()
    env = encrypt(b"test-key-0000", kek, aad=b"gemini:global:")

    with pytest.raises(SecretsError):
        decrypt(env, kek, aad=b"youtube:project:")


def test_one_altered_byte_in_payload_fails() -> None:
    kek = _kek()
    env = encrypt(b"test-key-0000", kek, aad=b"x")
    tampered = bytearray(env.encrypted_payload)
    tampered[-1] ^= 0x01
    altered = type(env)(bytes(tampered), env.encrypted_dek, env.key_version)

    with pytest.raises(SecretsError):
        decrypt(altered, kek, aad=b"x")


def test_two_encryptions_of_same_text_differ() -> None:
    kek = _kek()

    first = encrypt(b"test-key-0000", kek, aad=b"x")
    second = encrypt(b"test-key-0000", kek, aad=b"x")

    assert first.encrypted_payload != second.encrypted_payload
    assert first.encrypted_dek != second.encrypted_dek


def test_truncated_envelope_is_a_secrets_error_not_a_crash() -> None:
    kek = _kek()
    env = encrypt(b"test-key-0000", kek, aad=b"x")
    truncated = type(env)(env.encrypted_payload[:5], env.encrypted_dek, env.key_version)

    with pytest.raises(SecretsError) as info:
        decrypt(truncated, kek, aad=b"x")
    assert info.value.code == "secrets.decrypt_failed"
