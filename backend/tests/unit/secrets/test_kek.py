import base64

import pytest

from autochannel.secrets.errors import SecretsError
from autochannel.secrets.kek import EnvKekProvider


def test_valid_32_byte_key_is_loaded() -> None:
    key = base64.b64encode(b"k" * 32).decode()

    assert EnvKekProvider(key).get(1) == b"k" * 32


def test_16_byte_key_is_rejected() -> None:
    key = base64.b64encode(b"k" * 16).decode()

    with pytest.raises(SecretsError) as info:
        EnvKekProvider(key)
    assert info.value.code == "secrets.invalid_master_key"


def test_empty_key_explains_how_to_generate() -> None:
    with pytest.raises(SecretsError) as info:
        EnvKekProvider("")

    assert info.value.code == "secrets.missing_master_key"
    assert "secrets.token_bytes(32)" in info.value.message
