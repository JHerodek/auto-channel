"""Início e desconexão do OAuth de TikTok, Instagram e Facebook (F5-T27, ADR-013).

O início é autenticado (token da instância) e devolve a URL de consentimento. O retorno chega
pelo relay HTTPS ao callback genérico (`relay.py`), que entrega o `code` ao fluxo da rede. O
`redirect_uri` é sempre `<relay>/oauth/<rede>/`, com o relay vindo da configuração
(`AUTOCHANNEL_OAUTH_RELAY_URL`), nunca de entrada do usuário. X fica fora (spike F5-T08).
"""

import secrets
import uuid
from datetime import timedelta
from typing import Any, Final

import structlog
from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.oauth_state import OAuthState
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.publishers.facebook.auth import build_authorize_url as facebook_authorize_url
from autochannel.publishers.instagram.auth import LOGIN_TYPES
from autochannel.publishers.instagram.auth import build_authorize_url as instagram_authorize_url
from autochannel.publishers.meta.flow import FacebookFlow, InstagramFlow
from autochannel.publishers.meta_tokens import load_app
from autochannel.publishers.oauth import OAuthFlow
from autochannel.publishers.tiktok.auth import build_authorize_url as tiktok_authorize_url
from autochannel.publishers.tiktok.flow import TikTokFlow
from autochannel.publishers.tiktok.tokens import load_client
from autochannel.publishers.youtube.auth import new_pkce
from autochannel.secrets.service import CredentialService

logger = structlog.get_logger()
STATE_TTL: Final = timedelta(minutes=10)
PLATFORMS: Final = ("tiktok", "instagram", "facebook")
DISCONNECTED: Final = "disconnected"

router = APIRouter(prefix="/projects/{project_id}/oauth", tags=["oauth"])


class StartIn(BaseModel):
    """Corpo opcional do início. `login_type` só vale (e é obrigatório) para o Instagram."""

    login_type: str | None = None


class DisconnectOut(BaseModel):
    """Resultado da desconexão: nunca devolve segredo, só o estado."""

    status: str
    disconnected_accounts: int


def _relay_redirect_uri(app_state_url: str, platform: str) -> str:
    """`<relay>/oauth/<rede>/`, só com a raiz HTTPS da configuração."""
    base = app_state_url.strip().rstrip("/")
    if not base.startswith("https://"):
        raise DomainError(
            code="oauth.relay_not_configured",
            title="Relay do OAuth não configurado",
            status=409,
            detail="Configure a URL HTTPS do relay do OAuth (AUTOCHANNEL_OAUTH_RELAY_URL).",
        )
    return f"{base}/oauth/{platform}/"


def _check_platform(platform: str) -> None:
    if platform == "x":
        raise DomainError(
            code="oauth.platform_unavailable",
            title="Rede ainda não disponível",
            status=409,
            detail="A conexão com o X ainda não está disponível neste app.",
        )
    if platform not in PLATFORMS:
        raise DomainError(code="oauth.platform_unknown", title="Rede desconhecida", status=404)


async def _new_request(
    session: AsyncSession,
    request: Request,
    project_id: uuid.UUID,
    platform: str,
    *,
    verifier: str,
    extra: dict[str, Any],
) -> str:
    """Grava o pedido (`state` `<porta>.<nonce>`, 256 bits, 10 min, uso único); devolve o state."""
    now = utcnow()
    await session.execute(
        delete(OAuthState).where(
            OAuthState.project_id == project_id,
            (OAuthState.used_at.is_not(None)) | (OAuthState.expires_at < now),
        )
    )
    state = f"{request.app.state.oauth_port}.{secrets.token_urlsafe(32)}"
    session.add(
        OAuthState(
            state=state,
            project_id=project_id,
            platform=platform,
            code_verifier=verifier,
            created_at=now,
            expires_at=now + STATE_TTL,
            extra=extra,
        )
    )
    await session.flush()
    return state


@router.post("/{platform}/start")
async def start_network(
    platform: str,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
    body: StartIn | None = None,
) -> dict[str, Any]:
    _check_platform(platform)
    project_id = context.project_id
    kek = request.app.state.kek
    login_type = (body.login_type if body else None) or ""
    if platform == "instagram" and login_type not in LOGIN_TYPES:
        raise DomainError(
            code="instagram.login_type",
            title="Tipo de login do Instagram",
            status=422,
            detail=f"Informe o tipo de login: {' ou '.join(LOGIN_TYPES)}.",
        )
    # Antes de gastar um pedido: o app da rede e o relay precisam estar configurados.
    redirect_uri = _relay_redirect_uri(request.app.state.oauth_relay_url, platform)
    if platform == "tiktok":
        client = await load_client(session, kek, project_id)
        pkce = new_pkce()
        state = await _new_request(
            session, request, project_id, platform, verifier=pkce.verifier, extra={}
        )
        url = tiktok_authorize_url(
            client_key=client.client_key,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=pkce.challenge,
        )
    else:
        app = await load_app(session, kek, project_id)
        # Meta sem PKCE (ADR-013 §4): o campo guarda só o identificador do pedido, não vai à Meta.
        request_id = secrets.token_urlsafe(32)
        extra = {"login_type": login_type} if platform == "instagram" else {}
        state = await _new_request(
            session, request, project_id, platform, verifier=request_id, extra=extra
        )
        url = (
            instagram_authorize_url(
                login_type, app_id=app.app_id, redirect_uri=redirect_uri, state=state
            )
            if platform == "instagram"
            else facebook_authorize_url(app_id=app.app_id, redirect_uri=redirect_uri, state=state)
        )
    return {"authorize_url": url, "expires_in_s": int(STATE_TTL.total_seconds())}


@router.post("/{platform}/actions/disconnect", response_model=DisconnectOut)
async def disconnect_network(
    platform: str, session: SessionDep, context: ProjectContextDep, request: Request
) -> DisconnectOut:
    """Desconecta a rede do projeto: apaga o segredo do cofre e marca a conta como `disconnected`.

    A linha da conta fica (as publicações apontam para ela). Não há revogação remota: nenhum
    endpoint de revogação foi verificado. TODO(F5-T26): revogar o token na rede.
    """
    _check_platform(platform)
    accounts = list(
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.project_id == context.project_id,
                SocialAccount.platform == platform,
                SocialAccount.status != DISCONNECTED,
            )
        )
    )
    if not accounts:
        raise DomainError(
            code="oauth.not_connected",
            title="Nenhuma conta conectada",
            status=409,
            detail="Este projeto não tem conta conectada nesta rede.",
        )
    vault = CredentialService(session, request.app.state.kek)
    now = utcnow()
    for account in accounts:
        credential_id = account.credential_id
        if credential_id is not None:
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
            before={"platform": platform, "status": "connected"},
            after={"platform": platform, "status": DISCONNECTED},
        )
    return DisconnectOut(status=DISCONNECTED, disconnected_accounts=len(accounts))


def build_flows(app: FastAPI) -> dict[str, OAuthFlow]:
    """Fluxos do relay. Leem o estado do app a cada uso: testes trocam o transporte e o relay."""

    def redirect(platform: str) -> Any:
        return lambda: _relay_redirect_uri(app.state.oauth_relay_url, platform)

    def transport() -> Any:
        return app.state.oauth_transport

    kek = app.state.kek
    return {
        "tiktok": TikTokFlow(kek=kek, redirect_uri=redirect("tiktok"), transport=transport),
        "instagram": InstagramFlow(
            kek=kek, redirect_uri=redirect("instagram"), transport=transport
        ),
        "facebook": FacebookFlow(kek=kek, redirect_uri=redirect("facebook"), transport=transport),
    }
