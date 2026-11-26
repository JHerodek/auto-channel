"""OAuth do YouTube: início (autenticado) e retorno no loopback (isento do token, com `state`).

O retorno chega ao navegador do sistema, que não tem o cookie do token da instância. Por isso a
rota de callback é isenta do token, e a segurança fica no `state` de uso único (atômico), no
PKCE e no prazo curto. Nenhuma outra rota é isentada.
"""

import html
import secrets
import uuid
from datetime import timedelta
from typing import Any, cast

import httpx
import structlog
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.oauth_state import OAuthState
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.pipeline.youtube_account_data import purge_account_data
from autochannel.providers.llm.errors import LLMError
from autochannel.publishers.youtube.auth import (
    SCOPES,
    GoogleTokenRevoker,
    build_authorize_url,
    exchange_code,
    fetch_own_channel,
    granted_scopes,
    new_pkce,
    revoke_quietly,
)
from autochannel.publishers.youtube.tokens import load_client
from autochannel.secrets.service import CredentialService, ScopeRef

PLATFORM = "youtube"
DISCONNECTED = "disconnected"
logger = structlog.get_logger()
STATE_TTL = timedelta(minutes=10)
CALLBACK_PATH = "/api/v1/oauth/youtube/callback"

start_router = APIRouter(prefix="/projects/{project_id}/oauth/youtube", tags=["oauth"])
callback_router = APIRouter(prefix="/oauth/youtube", tags=["oauth"])


class DisconnectOut(BaseModel):
    """Resultado da desconexão: nunca devolve segredo, só o estado."""

    status: str
    disconnected_accounts: int
    remote_revoked: bool


def _page(title: str, message: str, status: int = 200) -> HTMLResponse:
    body = (
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
        "<p>Você pode fechar esta janela.</p></html>"
    )
    # O `code` e o `state` ficam na URL do pedido: a resposta não pode ir para cache.
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


async def begin_authorization(
    session: AsyncSession,
    request: Request,
    project_id: uuid.UUID,
    *,
    scopes: tuple[str, ...],
    include_granted_scopes: bool,
) -> dict[str, Any]:
    """Cria o pedido OAuth (state + PKCE) e devolve a URL de consentimento com os `scopes`.

    É o fluxo único da conexão inicial (`SCOPES`) e da ativação da receita (`REVENUE_SCOPES`,
    com `include_granted_scopes` para o Google somar aos escopos já concedidos).
    """
    client_id, _ = await load_client(session, request.app.state.kek, project_id)
    now = utcnow()
    await session.execute(
        delete(OAuthState).where(
            OAuthState.project_id == project_id,
            (OAuthState.used_at.is_not(None)) | (OAuthState.expires_at < now),
        )
    )
    pkce = new_pkce()
    state = secrets.token_urlsafe(32)
    session.add(
        OAuthState(
            state=state,
            project_id=project_id,
            platform=PLATFORM,
            code_verifier=pkce.verifier,
            created_at=now,
            expires_at=now + STATE_TTL,
        )
    )
    await session.flush()
    redirect_uri = f"{request.app.state.oauth_base_url}{CALLBACK_PATH}"
    url = build_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=pkce.challenge,
        scopes=scopes,
        include_granted_scopes=include_granted_scopes,
    )
    return {
        "authorize_url": url,
        "scopes": list(scopes),
        "expires_in_s": int(STATE_TTL.total_seconds()),
    }


@start_router.post("/start")
async def start(
    session: SessionDep, context: ProjectContextDep, request: Request
) -> dict[str, Any]:
    return await begin_authorization(
        session, request, context.project_id, scopes=SCOPES, include_granted_scopes=False
    )


@start_router.post("/actions/disconnect", response_model=DisconnectOut)
async def disconnect(
    session: SessionDep, context: ProjectContextDep, request: Request
) -> DisconnectOut:
    """Desconecta o YouTube do projeto: revoga o token no Google (falha de rede não bloqueia),
    apaga o segredo do cofre e marca a conta como `disconnected`. A linha da conta fica (as
    publicações apontam para ela); reconectar o mesmo canal a reativa."""
    accounts = list(
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.project_id == context.project_id,
                SocialAccount.platform == PLATFORM,
                SocialAccount.status != DISCONNECTED,
            )
        )
    )
    if not accounts:
        raise DomainError(
            code="oauth.not_connected",
            title="Nenhuma conta do YouTube conectada",
            status=409,
            detail="Este projeto não tem conta do YouTube conectada.",
        )
    vault = CredentialService(session, request.app.state.kek)
    revoker = request.app.state.token_revoker or GoogleTokenRevoker(
        transport=request.app.state.oauth_transport
    )
    remote_revoked = True
    now = utcnow()
    for account in accounts:
        credential_id = account.credential_id
        if credential_id is not None:
            try:
                token = await vault.reveal(credential_id)
            except Exception as error:
                logger.warning("oauth.youtube.reveal_failed", error_type=type(error).__name__)
                remote_revoked = False
            else:
                remote_revoked = await revoke_quietly(revoker, token) and remote_revoked
            account.credential_id = None
            await session.flush()
            await vault.delete(credential_id)
        account.status = DISCONNECTED
        account.scopes = []
        account.updated_at = now
        await audit_request(
            session,
            request,
            action="social_account.disconnect",
            entity="social_account",
            entity_id=account.external_account_id,
            project_id=context.project_id,
            before={"platform": PLATFORM, "status": "connected"},
            after={"platform": PLATFORM, "status": DISCONNECTED},
        )
        # A conta já está desconectada no banco (flush) antes da exclusão, que conta as demais.
        await session.flush()
        purged = await purge_account_data(
            session, project_id=context.project_id, account_id=account.id
        )
        await audit_request(
            session,
            request,
            action="youtube.analytics.purge",
            entity="social_account",
            entity_id=account.external_account_id,
            project_id=context.project_id,
            after={
                "snapshots": purged.snapshots,
                "revenue_entries": purged.revenue_entries,
                "strategy_reports": purged.strategy_reports,
                "channel_revenue_purged": purged.channel_revenue_purged,
            },
        )
    return DisconnectOut(
        status=DISCONNECTED,
        disconnected_accounts=len(accounts),
        remote_revoked=remote_revoked,
    )


@callback_router.get("/callback", response_class=HTMLResponse)
async def callback(
    request: Request,
    session: SessionDep,
    state: str = Query(default="", max_length=128),
    code: str = Query(default="", max_length=2048),
    error: str = Query(default="", max_length=128),
) -> HTMLResponse:
    if error:
        return _page("Conexão não concluída", "O Google não autorizou a conexão.", 400)
    if not state or not code:
        return _page("Conexão inválida", "Pedido sem código ou sem estado.", 400)
    row = await session.get(OAuthState, state)
    # Um `state` de outra rede (TikTok, X...) não pode ser gasto aqui.
    if row is None or row.platform != PLATFORM:
        return _page("Conexão inválida", "Este pedido não existe. Inicie a conexão de novo.", 400)
    if row.used_at is not None:
        return _page("Conexão já usada", "Este pedido já foi concluído.", 400)
    if row.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        return _page("Conexão expirada", "Inicie a conexão de novo pelo app.", 400)
    # Consumo atômico: só uma requisição vence, mesmo que o mesmo state chegue duas vezes.
    now = utcnow()
    consumed = await session.execute(
        update(OAuthState)
        .where(
            OAuthState.state == state,
            OAuthState.used_at.is_(None),
            OAuthState.platform == PLATFORM,  # as condições valem no próprio UPDATE
            # Sem fuso, como as datas que o SQLite devolve (a avaliação do UPDATE é em Python).
            OAuthState.expires_at >= now.replace(tzinfo=None),
        )
        .values(used_at=now)
    )
    if cast(CursorResult[Any], consumed).rowcount != 1:
        return _page("Conexão já usada", "Este pedido já foi concluído ou expirou.", 400)
    project_id = row.project_id
    client_id, client_secret = await load_client(session, request.app.state.kek, project_id)
    redirect_uri = f"{request.app.state.oauth_base_url}{CALLBACK_PATH}"
    transport = request.app.state.oauth_transport
    try:
        tokens = await exchange_code(
            client_id=client_id,
            client_secret=client_secret,
            code=code,
            code_verifier=row.code_verifier,
            redirect_uri=redirect_uri,
            transport=transport,
        )
        channel_id, title = await fetch_own_channel(tokens.access_token, transport=transport)
    except (LLMError, httpx.HTTPError) as error:
        # Texto fixo na página; o tipo do erro vai só para o log, sem detalhe de rede.
        logger.warning("oauth.youtube.exchange_failed", error_type=type(error).__name__)
        return _page("Conexão não concluída", "Falha ao falar com o Google. Tente de novo.", 502)

    # Os escopos reais do consentimento (inclui o monetário quando a receita foi ativada).
    scopes = list(granted_scopes(tokens.scope))
    vault = CredentialService(session, request.app.state.kek)
    view = await vault.store(
        ScopeRef("project", project_id),
        PLATFORM,
        "oauth_token",
        title or channel_id,
        tokens.refresh_token,
        scopes=scopes,
    )
    now = utcnow()
    account = await session.scalar(
        select(SocialAccount).where(
            SocialAccount.project_id == project_id,
            SocialAccount.platform == PLATFORM,
            SocialAccount.external_account_id == channel_id,
        )
    )
    if account is None:
        account = SocialAccount(
            project_id=project_id,
            platform=PLATFORM,
            external_account_id=channel_id,
            connected_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(account)
    previous_credential = account.credential_id
    account.display_name = title or channel_id
    account.credential_id = view.id
    account.scopes = scopes
    account.status = "connected"
    account.updated_at = now
    if previous_credential is not None and previous_credential != view.id:
        # Reconexão: o refresh token anterior não serve mais; revoga no Google (falha de rede
        # não bloqueia) e remove do cofre.
        revoker = request.app.state.token_revoker or GoogleTokenRevoker(transport=transport)
        try:
            old_token = await vault.reveal(previous_credential)
        except Exception as error:
            logger.warning("oauth.youtube.reveal_failed", error_type=type(error).__name__)
        else:
            await revoke_quietly(revoker, old_token)
        await vault.delete(previous_credential)
    await audit_request(
        session,
        request,
        action="social_account.connect",
        entity="social_account",
        entity_id=channel_id,
        project_id=project_id,
        after={"platform": PLATFORM},
    )
    return _page("Conta conectada", f"O canal '{title or channel_id}' foi conectado.")
