import re

import pytest

from autochannel.api.auth.passwords import (
    generate_recovery_code,
    hash_password,
    hash_recovery_code,
    validate_password,
    verify_password,
    verify_recovery_code,
)
from autochannel.domain.errors import DomainError


def test_hash_is_not_the_password_and_verifies_only_the_right_one() -> None:
    hashed = hash_password("senha-correta-1")

    assert hashed != "senha-correta-1"
    assert verify_password(hashed, "senha-correta-1") is True
    assert verify_password(hashed, "senha-errada-22") is False


def test_recovery_code_has_four_groups_of_five_and_differs_each_time() -> None:
    first = generate_recovery_code()
    second = generate_recovery_code()

    assert re.fullmatch(r"[A-Z2-7]{5}(-[A-Z2-7]{5}){3}", first)
    assert first != second


def test_recovery_code_verifies_case_insensitively() -> None:
    code = "K7QF2-M9XPA-3TWBC-HJ6ND"
    stored = hash_recovery_code(code)

    assert verify_recovery_code(stored, code.lower()) is True
    assert verify_recovery_code(stored, "AAAAA-AAAAA-AAAAA-AAAAA") is False


def test_short_password_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        validate_password("curta")

    assert info.value.code == "auth.weak_password"
