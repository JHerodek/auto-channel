"""Tokens dos agentes de render (F6-T01a).

O token aparece uma única vez; o banco guarda só o hash.
"""

import hashlib
import hmac
import secrets
from typing import Final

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
