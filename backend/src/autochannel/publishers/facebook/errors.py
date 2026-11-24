"""Erros da Graph API para Páginas do Facebook, em pt-BR com a ação (F5-T07 passo 4)."""

from typing import Any

TOKEN_CODES = frozenset({190})
PERMISSION_CODES = frozenset({10, 200})
RATE_CODES = frozenset({4, 17, 32, 613})


def user_message(body: dict[str, Any]) -> str:
    error = body.get("error") or {}
    code = error.get("code")
    if code in TOKEN_CODES:
        return "o token da Página expirou ou foi revogado: reconecte o Facebook"
    if code in PERMISSION_CODES:
        return "falta permissão da Página ou revisão do app na Meta para publicar"
    if code in RATE_CODES:
        return "a Meta limitou as publicações da Página agora: a publicação será tentada de novo"
    message = str(error.get("message") or "")
    return (
        f"a Meta recusou a publicação: {message[:200]}"
        if message
        else "a Meta recusou a publicação"
    )
