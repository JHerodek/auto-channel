"""Fluxos de conexão do Instagram e do Facebook (Meta): troca do `code` e conta (F5-T27).

A Meta não usa PKCE aqui (ADR-013 §4): a proteção é o `state` de uso único com a porta conferida
mais o `app_secret`, exigido na troca e guardado no cofre. Por isso o campo `code_verifier` do
pedido guarda só um **identificador aleatório do pedido** (não é enviado à Meta); é por ele que o
Instagram recupera o tipo de login escolhido no início (`OAuthState.extra`), já que o retorno do
relay traz apenas `code` e `state`.

TODO(F5-T26): os endpoints de troca do código e de descoberta do perfil do Instagram abaixo não
estão nos módulos `auth.py` e **não foram verificados** com a conta real; a versão da Graph API é a
mesma dos publishers (SPIKE).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.oauth_state import OAuthState
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.facebook.auth import list_pages
from autochannel.publishers.instagram.auth import (
    GRAPH_VERSION,
    LOGIN_TYPES,
    MetaRevokedError,
    exchange_long_lived,
)
from autochannel.publishers.meta_tokens import (
    FACEBOOK_LOGIN,
    dump_token_payload,
    load_app,
)
from autochannel.publishers.oauth_account import connect_account
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService

logger = structlog.get_logger()
GRAPH_HOST = "https://graph.facebook.com"
# TODO(F5-T26): confirmar este endpoint do Business Login for Instagram.
IG_CODE_ENDPOINT = "https://api.instagram.com/oauth/access_token"
IG_LOGIN = "business_login_for_instagram"
Transport = Callable[[], httpx.AsyncBaseTransport | None]


class _FlowError(Exception):
    """Falha controlada do fluxo; a mensagem é segura para a página (sem segredo)."""


def _failure(detail: str, code: str = "oauth.exchange_failed") -> DomainError:
    return DomainError(code=code, title="Conexão não concluída", status=400, detail=detail)


def _log_and_wrap(error: Exception, platform: str) -> DomainError:
    # Só o tipo do erro vai ao log: a mensagem do provedor pode trazer dados da conta.
    logger.warning(f"oauth.{platform}.exchange_failed", error_type=type(error).__name__)
    if isinstance(error, _FlowError):
        return _failure(str(error))
    return _failure("A Meta não concluiu a conexão. Inicie de novo pelo app.")


_RECOVERABLE = (
    PermanentError,
    RetryableError,
    MetaRevokedError,
    httpx.HTTPError,
    ValueError,  # inclui o JSON inválido da resposta
    KeyError,
    TypeError,
    _FlowError,
)


async def _post_form(
    url: str, data: dict[str, str], transport: httpx.AsyncBaseTransport | None
) -> dict[str, Any]:
    """POST de formulário: o `code` e o `app_secret` ficam fora da URL e do log."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        response = await client.post(url, data=data)
    body: Any = response.json()
    if response.status_code >= 400 or not isinstance(body, dict) or "error" in body:
        raise _FlowError("A Meta recusou a conexão. Inicie de novo pelo app.")
    return body


async def _get_json(
    url: str, params: dict[str, str], token: str, transport: httpx.AsyncBaseTransport | None
) -> dict[str, Any]:
    async with httpx.AsyncClient(
        timeout=30.0, transport=transport, follow_redirects=False
    ) as client:
        response = await client.get(
            url, params=params, headers={"Authorization": f"Bearer {token}"}
        )
    body: Any = response.json()
    if response.status_code >= 400 or not isinstance(body, dict) or "error" in body:
        raise _FlowError("A Meta recusou a consulta da conta. Inicie de novo pelo app.")
    return body


class InstagramFlow:
    def __init__(
        self, *, kek: KekProvider, redirect_uri: Callable[[], str], transport: Transport
    ) -> None:
        self._kek = kek
        self._redirect_uri = redirect_uri
        self._transport = transport

    async def _login_type(
        self, session: AsyncSession, project_id: uuid.UUID, request_id: str
    ) -> str:
        row = await session.scalar(
            select(OAuthState).where(
                OAuthState.project_id == project_id,
                OAuthState.platform == "instagram",
                OAuthState.code_verifier == request_id,
            )
        )
        login_type = str((row.extra if row is not None else {}).get("login_type", ""))
        if login_type not in LOGIN_TYPES:
            raise _failure("O pedido não tem o tipo de login. Inicie de novo pelo app.")
        return login_type

    async def complete(
        self,
        session: AsyncSession,
        *,
        project_id: uuid.UUID,
        code: str,
        code_verifier: str,
    ) -> str:
        login_type = await self._login_type(session, project_id, code_verifier)
        app = await load_app(session, self._kek, project_id)
        transport = self._transport()
        now = datetime.now(UTC)
        try:
            found: list[tuple[str, str]]  # (id do perfil, nome de usuário)
            if login_type == FACEBOOK_LOGIN:
                body = await _post_form(
                    f"{GRAPH_HOST}/{GRAPH_VERSION}/oauth/access_token",
                    {
                        "client_id": app.app_id,
                        "client_secret": app.app_secret,
                        "redirect_uri": self._redirect_uri(),
                        "code": code,
                    },
                    transport,
                )
                long_token = await exchange_long_lived(
                    login_type,
                    app=app,
                    short_token=str(body["access_token"]),
                    now=now,
                    transport=transport,
                )
                # TODO(F5-T26): confirmar o campo `instagram_business_account` em `/me/accounts`.
                pages = await _get_json(
                    f"{GRAPH_HOST}/{GRAPH_VERSION}/me/accounts",
                    {"fields": "instagram_business_account{id,username}"},
                    long_token.access_token,
                    transport,
                )
                found = []
                for page in pages.get("data", []):
                    profile = page.get("instagram_business_account")
                    if isinstance(profile, dict) and profile.get("id"):
                        found.append((str(profile["id"]), str(profile.get("username", ""))))
            else:
                body = await _post_form(
                    IG_CODE_ENDPOINT,
                    {
                        "client_id": app.app_id,
                        "client_secret": app.app_secret,
                        "grant_type": "authorization_code",
                        "redirect_uri": self._redirect_uri(),
                        "code": code,
                    },
                    transport,
                )
                # TODO(F5-T26): a resposta pode vir como objeto ou como `{"data": [objeto]}`.
                item = body["data"][0] if "data" in body else body
                long_token = await exchange_long_lived(
                    login_type,
                    app=app,
                    short_token=str(item["access_token"]),
                    now=now,
                    transport=transport,
                )
                found = [(str(item["user_id"]), "")]
        except _RECOVERABLE as error:
            raise _log_and_wrap(error, "instagram") from error
        if not found:
            raise _failure(
                "Nenhum perfil profissional do Instagram está ligado a esta conta da Meta.",
                "oauth.no_instagram_profile",
            )
        vault = CredentialService(session, self._kek)
        payload = dump_token_payload(long_token.access_token, long_token.expires_at)
        for profile_id, username in found:
            await connect_account(
                session,
                vault,
                project_id=project_id,
                platform="instagram",
                external_account_id=profile_id,
                display_name=username,
                secret=payload,
                scopes=[],
                extra={"login_type": login_type},
            )
        return f"{len(found)} perfil(is) do Instagram conectado(s)."


class FacebookFlow:
    def __init__(
        self, *, kek: KekProvider, redirect_uri: Callable[[], str], transport: Transport
    ) -> None:
        self._kek = kek
        self._redirect_uri = redirect_uri
        self._transport = transport

    async def complete(
        self,
        session: AsyncSession,
        *,
        project_id: uuid.UUID,
        code: str,
        code_verifier: str,
    ) -> str:
        app = await load_app(session, self._kek, project_id)
        transport = self._transport()
        try:
            body = await _post_form(
                f"{GRAPH_HOST}/{GRAPH_VERSION}/oauth/access_token",
                {
                    "client_id": app.app_id,
                    "client_secret": app.app_secret,
                    "redirect_uri": self._redirect_uri(),
                    "code": code,
                },
                transport,
            )
            long_token = await exchange_long_lived(
                FACEBOOK_LOGIN,
                app=app,
                short_token=str(body["access_token"]),
                now=datetime.now(UTC),
                transport=transport,
            )
            pages = await list_pages(long_token.access_token, transport=transport)
        except _RECOVERABLE as error:
            raise _log_and_wrap(error, "facebook") from error
        if not pages:
            raise _failure(
                "Nenhuma Página do Facebook foi liberada para o app.", "oauth.no_facebook_page"
            )
        vault = CredentialService(session, self._kek)
        # Conecta as Páginas que a Meta devolveu (as liberadas no consentimento).
        # TODO(F5-T26): confirmar que o diálogo restringe `/me/accounts` às Páginas escolhidas.
        for page in pages:
            await connect_account(
                session,
                vault,
                project_id=project_id,
                platform="facebook",
                external_account_id=page.page_id,
                display_name=page.name,
                # Token da Página derivado de token de usuário de longa duração: não vence.
                secret=dump_token_payload(page.access_token, None),
                scopes=[],
            )
        return f"{len(pages)} Página(s) do Facebook conectada(s)."
