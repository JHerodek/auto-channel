"""Access token do TikTok a partir do cofre (F5-T04 passo 2).

Como no YouTube, o access token não é guardado: cada publicação renova a partir do refresh token
cifrado. O TikTok **rotaciona** o refresh token a cada renovação, então:
- o valor novo é gravado com commit logo após a renovação, antes de o acesso ser usado;
- a leitura e a renovação ficam sob uma trava por conta: dois jobs da mesma conta não usam o
  mesmo refresh token (o segundo receberia `invalid_grant` e a conta seria marcada por engano).
A trava é em memória: vale porque a instalação roda como processo único (ADR-011).
"""

import asyncio
import uuid

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.publishers.account_ref import TokenAccount
from autochannel.publishers.tiktok.auth import (
    ClientCredentials,
    TikTokRevokedError,
    parse_client_payload,
    refresh,
)
from autochannel.publishers.youtube.tokens import mark_revoked
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

CLIENT_PROVIDER = "tiktok_app"
_account_locks: dict[uuid.UUID, asyncio.Lock] = {}


def _lock_for(account_id: uuid.UUID) -> asyncio.Lock:
    return _account_locks.setdefault(account_id, asyncio.Lock())


async def load_client(
    session: AsyncSession, kek: KekProvider, project_id: uuid.UUID
) -> ClientCredentials:
    """Credencial do app TikTok: do projeto, senão a global; sem nenhuma, 409."""
    vault = CredentialService(session, kek)
    for scope in (ScopeRef("project", project_id), ScopeRef("global", None)):
        for view in await vault.list_for(scope):
            if view.provider == CLIENT_PROVIDER:
                return parse_client_payload(await vault.reveal(view.id))
    raise DomainError(
        code="tiktok.client_not_configured",
        title="App do TikTok não configurado",
        status=409,
        detail="Cadastre a chave e o segredo do app em Configurações, em Credenciais.",
    )


async def access_token_for(
    session: AsyncSession | None,
    kek: KekProvider,
    account: TokenAccount,
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> str:
    """Access token da conta. O refresh token novo é gravado antes de devolver o acesso.

    Com `session_factory`, a leitura do cofre, o HTTP e a gravação do refresh novo usam sessões
    curtas separadas: o lock de escrita do SQLite não fica preso durante a rede (F5-T28). A trava
    por conta continua cobrindo as três etapas.
    """
    if account.credential_id is None:
        raise PermanentError("tiktok.no_credential", "conta sem credencial, reconecte")
    credential_id = account.credential_id
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        return await _refresh_in_session(session, kek, account, credential_id, transport)

    async with _lock_for(account.id):
        # Lido dentro da trava: quem entrou depois usa o refresh token já trocado.
        async with session_factory() as short:
            client = await load_client(short, kek, account.project_id)
            current = await CredentialService(short, kek).reveal(credential_id)
        try:
            tokens = await refresh(client=client, refresh_token=current, transport=transport)
        except TikTokRevokedError as error:
            await mark_revoked(None, session_factory, account.id)
            raise PermanentError("tiktok.token_revoked", str(error)) from error
        async with session_factory() as short:
            await CredentialService(short, kek).replace(credential_id, tokens.refresh_token)
            await short.commit()  # o refresh novo vale mais que o acesso: grava já
    return tokens.access_token


async def _refresh_in_session(
    session: AsyncSession,
    kek: KekProvider,
    account: TokenAccount,
    credential_id: uuid.UUID,
    transport: httpx.AsyncBaseTransport | None,
) -> str:
    """Caminho clássico, na sessão de quem chama (que controla a transação)."""
    client = await load_client(session, kek, account.project_id)
    vault = CredentialService(session, kek)
    async with _lock_for(account.id):
        # Lido dentro da trava: quem entrou depois usa o refresh token já trocado.
        current = await vault.reveal(credential_id)
        try:
            tokens = await refresh(client=client, refresh_token=current, transport=transport)
        except TikTokRevokedError as error:
            await mark_revoked(session, None, account.id)
            raise PermanentError("tiktok.token_revoked", str(error)) from error
        await vault.replace(credential_id, tokens.refresh_token)
        await session.commit()  # o refresh novo vale mais que o acesso: grava já
    return tokens.access_token
