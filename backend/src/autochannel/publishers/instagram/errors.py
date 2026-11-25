"""Erros da Graph API da Meta, traduzidos para pt-BR com a ação (F5-T05 passo 5)."""

from typing import Any

TOKEN_CODES = frozenset({190})
PERMISSION_CODES = frozenset({10, 200})
RATE_CODES = frozenset({4, 17, 32, 613})


def user_message(body: dict[str, Any]) -> str:
    """Mensagem para a UI, com a ação. A mensagem crua da Meta fica no log, não aqui."""
    error = body.get("error") or {}
    code = error.get("code")
    if code in TOKEN_CODES:
        return "o token do Instagram expirou ou foi revogado: reconecte a conta"
    if code in PERMISSION_CODES:
        return "o app precisa de revisão da Meta para publicar Reels"
    if code in RATE_CODES:
        return "a Meta limitou as publicações agora: a publicação será tentada de novo"
    return "a Meta recusou a publicação"


def status_error_message(body: dict[str, Any]) -> str:
    """O detalhe cru do processamento vai só ao log (no publicador), nunca à tela."""
    return "o processamento do vídeo falhou na Meta: confira o formato e tente de novo"
