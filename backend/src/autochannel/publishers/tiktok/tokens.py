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
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.publishers.tiktok.auth import (
    ClientCredentials,
    TikTokRevokedError,
    parse_client_payload,
    refresh,
)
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
    session: AsyncSession,
    kek: KekProvider,
    account: SocialAccount,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Access token da conta. O refresh token novo é gravado antes de devolver o acesso."""
    client = await load_client(session, kek, account.project_id)
    if account.credential_id is None:
        raise PermanentError("tiktok.no_credential", "conta sem credencial, reconecte")
    vault = CredentialService(session, kek)
    async with _lock_for(account.id):
        # Lido dentro da trava: quem entrou depois usa o refresh token já trocado.
        current = await vault.reveal(account.credential_id)
        try:
            tokens = await refresh(client=client, refresh_token=current, transport=transport)
        except TikTokRevokedError as error:
            account.status = "revoked"
            await session.flush()
            raise PermanentError("tiktok.token_revoked", str(error)) from error
        await vault.replace(account.credential_id, tokens.refresh_token)
        await session.commit()  # o refresh novo vale mais que o acesso: grava já
    return tokens.access_token
