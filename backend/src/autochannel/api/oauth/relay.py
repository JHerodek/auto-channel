"""Callback genérico do OAuth para TikTok, Instagram, Facebook e X (ADR-013, F5-T03 passo 3).

A página do relay HTTPS repassa `code` e `state` para `http://127.0.0.1:<porta>/api/v1/oauth/<rede>/callback`.
O `state` é `<porta>.<nonce>`: a porta precisa ser a desta instância e o pedido precisa existir, ser
da mesma rede, não ter expirado e não ter sido usado. O consumo é atômico: só uma requisição vence.
A rota é isenta do token da instância (ver `api/security.py`); a segurança é o `state` e o PKCE.
"""

import html
from typing import Any, Final, cast

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import update
from sqlalchemy.engine import CursorResult

from autochannel.api.deps import SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.oauth_state import OAuthState
from autochannel.domain.errors import DomainError

RELAY_PLATFORMS: Final = ("tiktok", "instagram", "facebook", "x")

router = APIRouter(prefix="/oauth", tags=["oauth"])


def _page(title: str, message: str, status: int = 200) -> HTMLResponse:
    body = (
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
        "<p>Você pode fechar esta janela.</p></html>"
    )
    # O code fica na URL do pedido: a resposta não pode ir para cache.
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def _port_of(state: str) -> int | None:
    """A porta do `state` (`<porta>.<nonce>`), ou None se o formato estiver errado."""
    port_text, separator, nonce = state.partition(".")
    if not separator or not nonce or not port_text.isascii() or not port_text.isdigit():
        return None
    return int(port_text)


@router.get("/{platform}/callback", response_class=HTMLResponse)
async def relay_callback(
    platform: str,
    request: Request,
    session: SessionDep,
    state: str = Query(default="", max_length=128),
    code: str = Query(default="", max_length=2048),
) -> HTMLResponse:
    if platform not in RELAY_PLATFORMS:
        return _page("Rede desconhecida", "Esta rede não faz parte do app.", 404)
    if not state or not code:
        return _page("Conexão inválida", "Pedido sem código ou sem estado.", 400)
    if _port_of(state) != request.app.state.oauth_port:
        return _page("Conexão inválida", "Este pedido não pertence a esta instância.", 400)
    flows: dict[str, Any] = request.app.state.oauth_flows
    flow = flows.get(platform)
    if flow is None:
        # Antes de gastar o `state`: a rede ainda não está ativa, e o pedido segue válido.
        return _page("Conexão indisponível", "Esta rede ainda não está ativa neste app.", 409)

    row = await session.get(OAuthState, state)
    if row is None or row.platform != platform:
        return _page("Conexão inválida", "Este pedido não existe. Inicie a conexão de novo.", 400)
    if row.used_at is not None:
        return _page("Conexão já usada", "Este pedido já foi concluído.", 400)
    if row.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        return _page("Conexão expirada", "Inicie a conexão de novo pelo app.", 400)

    # Consumo atômico: só uma requisição vence, mesmo que o mesmo `state` chegue duas vezes.
    now = utcnow()
    consumed = await session.execute(
        update(OAuthState)
        .where(
            OAuthState.state == state,
            OAuthState.used_at.is_(None),
            OAuthState.platform == platform,  # as condições valem no próprio UPDATE
            # Sem fuso, como as datas que o SQLite devolve (a avaliação do UPDATE é em Python).
            OAuthState.expires_at >= now.replace(tzinfo=None),
        )
        .values(used_at=now)
    )
    if cast(CursorResult[Any], consumed).rowcount != 1:
        return _page("Conexão já usada", "Este pedido já foi concluído.", 400)
    project_id, code_verifier = row.project_id, row.code_verifier
    await session.commit()  # o pedido fica gasto mesmo que a troca falhe

    try:
        message = await flow.complete(
            session, project_id=project_id, code=code, code_verifier=code_verifier
        )
    except DomainError as error:
        await session.rollback()
        return _page("Conexão não concluída", error.detail or error.title, 400)
    await session.commit()
    return _page("Conexão concluída", message)
