"""OAuth genérico por plataforma (F5-T03, passo 3): início autenticado e retorno no loopback.

O `state` gerado aqui é `"<porta>.<nonce>"`, com a porta do próprio servidor. No retorno, a porta
do `state` precisa ser a porta do servidor; senão a requisição é recusada. O `state` é de uso
único (consumo atômico), tem prazo curto e leva o `code_verifier` do PKCE, que não sai do app.

Plataformas com fluxo implementado: só o TikTok por enquanto. As demais respondem 409 até o spike
de redirect (F5-T03, passos 4 e 5) e a implementação do publicador.
"""

import html
import re
import secrets
from datetime import timedelta
from typing import Any, cast
from urllib.parse import urlparse

import httpx
import structlog
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.oauth_state import OAuthState
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.tiktok import auth as tiktok_auth
from autochannel.publishers.tiktok import tokens as tiktok_tokens
from autochannel.publishers.youtube.auth import new_pkce
from autochannel.secrets.service import CredentialService, ScopeRef

STATE_TTL = timedelta(minutes=10)
FLOWS = frozenset({"tiktok"})
STATE_RE = re.compile(r"(\d{4,5})\.[A-Za-z0-9_-]{20,}")
logger = structlog.get_logger()

start_router = APIRouter(prefix="/projects/{project_id}/oauth/{platform}", tags=["oauth"])
callback_router = APIRouter(prefix="/oauth/{platform}", tags=["oauth"])


def _require_flow(platform: str) -> None:
    if platform not in FLOWS:
        raise DomainError(
            code="oauth.platform_unavailable",
            title="Conexão indisponível nesta plataforma",
            status=409,
            detail=f"a conexão com {platform} ainda não está disponível",
        )


def _page(title: str, message: str, status: int = 200) -> HTMLResponse:
    body = (
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
        "<p>Você pode fechar esta janela.</p></html>"
    )
    return HTMLResponse(body, status_code=status)


def _server_port(request: Request) -> int | None:
    return urlparse(str(request.app.state.oauth_base_url)).port


def _callback_url(request: Request, platform: str) -> str:
    return f"{request.app.state.oauth_base_url}/api/v1/oauth/{platform}/callback"


@start_router.post("/start", operation_id="oauth_platform_start")
async def start(
    platform: str,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> dict[str, Any]:
    _require_flow(platform)
    client = await tiktok_tokens.load_client(session, request.app.state.kek, context.project_id)
    now = utcnow()
    await session.execute(
        delete(OAuthState).where(
            OAuthState.project_id == context.project_id,
            (OAuthState.used_at.is_not(None)) | (OAuthState.expires_at < now),
        )
    )
    pkce = new_pkce()
    state = f"{_server_port(request)}.{secrets.token_urlsafe(32)}"
    session.add(
        OAuthState(
            state=state,
            project_id=context.project_id,
            platform=platform,
            code_verifier=pkce.verifier,
            created_at=now,
            expires_at=now + STATE_TTL,
        )
    )
    await session.flush()
    url = tiktok_auth.build_authorize_url(
        client_key=client.client_key,
        redirect_uri=_callback_url(request, platform),
        state=state,
        code_challenge=pkce.challenge,
    )
    return {"authorize_url": url, "expires_in_s": int(STATE_TTL.total_seconds())}


@callback_router.get(
    "/callback", response_class=HTMLResponse, operation_id="oauth_platform_callback"
)
async def callback(
    platform: str,
    request: Request,
    session: SessionDep,
    state: str = Query(default="", max_length=128),
    code: str = Query(default="", max_length=2048),
    error: str = Query(default="", max_length=128),
) -> HTMLResponse:
    _require_flow(platform)
    if error:
        return _page("Conexão não concluída", "A plataforma não autorizou a conexão.", 400)
    if not state or not code:
        return _page("Conexão inválida", "Pedido sem código ou sem estado.", 400)
    match = STATE_RE.fullmatch(state)
    if match is None or int(match.group(1)) != _server_port(request):
        # A porta do `state` tem de ser a deste servidor: senão o retorno é de outra instância.
        return _page("Conexão inválida", "Este pedido não é deste aplicativo.", 400)
    row = await session.get(OAuthState, state)
    if row is None or row.platform != platform:
        return _page("Conexão inválida", "Este pedido não existe. Inicie a conexão de novo.", 400)
    if row.used_at is not None:
        return _page("Conexão já usada", "Este pedido já foi concluído.", 400)
    if row.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        return _page("Conexão expirada", "Inicie a conexão de novo pelo app.", 400)
    consumed = await session.execute(
        update(OAuthState)
        .where(OAuthState.state == state, OAuthState.used_at.is_(None))
        .values(used_at=utcnow())
    )
    if cast(CursorResult[Any], consumed).rowcount != 1:
        return _page("Conexão já usada", "Este pedido já foi concluído.", 400)

    project_id = row.project_id
    client = await tiktok_tokens.load_client(session, request.app.state.kek, project_id)
    transport = request.app.state.oauth_transport
    try:
        tokens = await tiktok_auth.exchange_code(
            client=client,
            code=code,
            redirect_uri=_callback_url(request, platform),
            code_verifier=row.code_verifier,
            transport=transport,
        )
    except (
        tiktok_auth.TikTokRevokedError,
        PermanentError,
        RetryableError,
        httpx.HTTPError,
    ) as err:
        # Texto fixo na página; o tipo do erro vai só para o log, sem detalhe de rede.
        logger.warning("oauth.exchange_failed", platform=platform, error_type=type(err).__name__)
        return _page(
            "Conexão não concluída", "Falha ao falar com a plataforma. Tente de novo.", 502
        )

    vault = CredentialService(session, request.app.state.kek)
    view = await vault.store(
        ScopeRef("project", project_id),
        platform,
        "oauth_token",
        tokens.open_id or platform,
        tokens.refresh_token,
        scopes=list(tiktok_auth.SCOPES),
    )
    now = utcnow()
    account = await session.scalar(
        select(SocialAccount).where(
            SocialAccount.project_id == project_id,
            SocialAccount.platform == platform,
            SocialAccount.external_account_id == tokens.open_id,
        )
    )
    if account is None:
        account = SocialAccount(
            project_id=project_id,
            platform=platform,
            external_account_id=tokens.open_id,
            connected_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(account)
    previous = account.credential_id
    account.display_name = tokens.open_id
    account.credential_id = view.id
    account.scopes = list(tiktok_auth.SCOPES)
    account.capabilities = {"native_schedule": False, "public_post": False}
    account.status = "connected"
    account.updated_at = now
    if previous is not None and previous != view.id:
        # Reconexão: o refresh token anterior não serve mais e sai do cofre.
        await vault.delete(previous)
    await audit_request(
        session,
        request,
        action="social_account.connect",
        entity="social_account",
        entity_id=tokens.open_id,
        project_id=project_id,
        after={"platform": platform},
    )
    return _page("Conta conectada", f"A conta de {platform} foi conectada.")
