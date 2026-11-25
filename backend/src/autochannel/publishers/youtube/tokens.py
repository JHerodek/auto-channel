"""Credenciais de uso: cliente OAuth do projeto e renovação do access token (F1-T23, passo 5).

O access token não é guardado: cada chamada renova a partir do refresh token cifrado no cofre.
Assim não há token vencido para cachear, ao custo de uma ida ao Google por publicação.
"""

import uuid

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.pipeline.youtube_account_data import purge_account_data
from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.publishers.account_ref import TokenAccount
from autochannel.publishers.youtube.auth import (
    TOKEN_ENDPOINT,
    parse_client_payload,
)
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

CLIENT_PROVIDER = "google_oauth_client"


async def load_client(
    session: AsyncSession, kek: KekProvider, project_id: uuid.UUID
) -> tuple[str, str | None]:
    """Cliente OAuth do projeto; sem ele, o global; sem nenhum, 409."""
    vault = CredentialService(session, kek)
    for scope in (ScopeRef("project", project_id), ScopeRef("global", None)):
        for view in await vault.list_for(scope):
            if view.provider == CLIENT_PROVIDER:
                return parse_client_payload(await vault.reveal(view.id))
    raise DomainError(
        code="oauth.client_not_configured",
        title="Cliente OAuth do Google não configurado",
        status=409,
        detail="Cadastre o cliente OAuth (Desktop app) em Configurações, em Credenciais.",
    )


async def refresh_access_token(
    *,
    client_id: str,
    client_secret: str | None,
    refresh_token: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Troca o refresh token por um access token. `invalid_grant` vira `RevokedGrantError`."""
    data = {"client_id": client_id, "grant_type": "refresh_token", "refresh_token": refresh_token}
    if client_secret:
        data["client_secret"] = client_secret
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.post(TOKEN_ENDPOINT, data=data)
        except httpx.TransportError as error:
            raise ProviderUnavailableError(str(error)) from error
    if response.status_code == 400 and _error_code(response) == "invalid_grant":
        raise RevokedGrantError("o Google revogou o acesso desta conta")
    if response.status_code == 429:
        raise RateLimitedError(None)
    if response.status_code >= 500:
        raise ProviderUnavailableError(str(response.status_code))
    response.raise_for_status()
    try:
        return str(response.json()["access_token"])
    except (ValueError, KeyError, TypeError) as error:
        raise ProviderAuthError("resposta inesperada do Google") from error


def _error_code(response: httpx.Response) -> str | None:
    try:
        value = response.json().get("error")
    except ValueError:
        return None
    return str(value) if value else None


class RevokedGrantError(Exception):
    """O refresh token não vale mais (revogado ou expirado)."""


async def access_token_for(
    session: AsyncSession | None,
    kek: KekProvider,
    account: TokenAccount,
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> str:
    """Access token da conta. Revogação marca a conta e pede reconexão (PermanentError).

    Com `session_factory`, o cofre é lido numa sessão curta que fecha antes do HTTP, e a revogação
    é gravada noutra: o lock de escrita do SQLite não fica preso durante a rede (F5-T28). Sem ela,
    usa a `session` recebida, que quem chama controla (comentários, analytics, receita).
    """
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        client_id, client_secret = await load_client(session, kek, account.project_id)
        if account.credential_id is None:
            raise PermanentError("youtube.no_credential", "conta sem credencial, reconecte")
        refresh = await CredentialService(session, kek).reveal(account.credential_id)
    else:
        async with session_factory() as short:
            client_id, client_secret = await load_client(short, kek, account.project_id)
            if account.credential_id is None:
                raise PermanentError("youtube.no_credential", "conta sem credencial, reconecte")
            refresh = await CredentialService(short, kek).reveal(account.credential_id)
    try:
        return await refresh_access_token(
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh,
            transport=transport,
        )
    except RevokedGrantError as error:
        await _revoke_and_purge(session, session_factory, account)
        raise PermanentError("youtube.token_revoked", str(error)) from error


async def _revoke_and_purge(
    session: AsyncSession | None,
    session_factory: async_sessionmaker[AsyncSession] | None,
    account: TokenAccount,
) -> None:
    """Marca a conta como revogada e apaga os dados da API do Google.

    Sem acesso, os dados da API não podem ficar; o CSV e os lançamentos manuais do usuário ficam.
    Com `session_factory` tudo é gravado numa sessão curta própria; sem ela, na sessão de quem
    chama, que grava antes de o erro desfazê-la.
    """
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        row = await session.get(SocialAccount, account.id)
        if row is not None:
            row.status = "revoked"
            await session.flush()
        await purge_account_data(
            session,
            project_id=account.project_id,
            account_id=account.id,
            include_user_imports=False,
        )
        return
    async with session_factory() as short:
        row = await short.get(SocialAccount, account.id)
        if row is not None:
            row.status = "revoked"
        await purge_account_data(
            short,
            project_id=account.project_id,
            account_id=account.id,
            include_user_imports=False,
        )
        await short.commit()


async def mark_revoked(
    session: AsyncSession | None,
    session_factory: async_sessionmaker[AsyncSession] | None,
    account_id: uuid.UUID,
) -> None:
    """Marca a conta como revogada: na sessão de quem chama, ou numa sessão curta própria."""
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        row = await session.get(SocialAccount, account_id)
        if row is not None:
            row.status = "revoked"
            await session.flush()
        return
    async with session_factory() as short:
        row = await short.get(SocialAccount, account_id)
        if row is not None:
            row.status = "revoked"
            await short.commit()
