"""Erros da Graph API para a Página do Facebook, em pt-BR com a ação (F5-T07 passo 4)."""

from typing import Any

TOKEN_CODES = frozenset({190})
PERMISSION_CODES = frozenset({10, 200})
RATE_CODES = frozenset({4, 17, 32, 613})


def user_message(body: dict[str, Any]) -> str:
    """Mensagem para a UI, com a ação. A mensagem crua da Meta não vai para a tela."""
    error = body.get("error") or {}
    code = error.get("code")
    if code in TOKEN_CODES:
        return "o token da Página expirou ou foi revogado: reconecte a Página"
    if code in PERMISSION_CODES:
        return "a Página precisa de permissão da Meta para publicar vídeos (revisão do app)"
    if code in RATE_CODES:
        return "a Meta limitou as publicações agora: a publicação será tentada de novo"
    return "a Meta recusou a publicação na Página"


def status_error_message(body: dict[str, Any]) -> str:
    status = body.get("status") or {}
    detail = str(status.get("video_status") or "") if isinstance(status, dict) else ""
    return (
        f"o processamento do vídeo falhou: {detail}"
        if detail
        else "o processamento do vídeo falhou"
    )
