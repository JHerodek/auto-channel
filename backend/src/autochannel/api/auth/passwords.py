"""Senhas com argon2id e código de recuperação de uso único (ADR-012)."""

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

from autochannel.domain.errors import DomainError

MIN_PASSWORD_LENGTH = 8
MIN_HYBRID_PASSWORD_LENGTH = 12  # painel online (F6-T05): senha exposta à internet
RECOVERY_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"  # base32, sem 0/1/8/9 (fácil de ditar)

_hasher = PasswordHasher()  # argon2id por padrão


def validate_password(password: str, min_length: int = MIN_PASSWORD_LENGTH) -> None:
    if len(password) < min_length:
        raise DomainError(
            code="auth.weak_password",
            title=f"A senha precisa de pelo menos {min_length} caracteres",
            status=422,
        )


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, ValueError):
        return False


def generate_recovery_code() -> str:
    """Quatro grupos de cinco caracteres base32, ex.: `K7QF2-M9XPA-3TWBC-HJ6ND`."""
    groups = ("".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(5)) for _ in range(4))
    return "-".join(groups)


def hash_recovery_code(code: str) -> str:
    """O código é tratado como segredo: guarda-se só o hash (argon2id)."""
    return _hasher.hash(code.strip().upper())


def verify_recovery_code(code_hash: str, code: str) -> bool:
    return verify_password(code_hash, code.strip().upper())
