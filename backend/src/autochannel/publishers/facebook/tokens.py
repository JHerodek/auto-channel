"""Token da Página do Facebook a partir do cofre (F5-T07 passo 2).

O token de Página guardado no cofre é de longa duração e não rotaciona: a leitura é direta.
Quando a Meta recusa o token (erro 190), o publicador devolve a mensagem de reconexão.
"""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import PermanentError
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService


async def access_token_for(
    session: AsyncSession,
    kek: KekProvider,
    account: SocialAccount,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Token da Página da conta. Sem credencial, a conta precisa ser reconectada."""
    del transport  # sem renovação: o token da Página não passa pela rede aqui
    if account.credential_id is None:
        raise PermanentError("facebook.no_credential", "conta sem credencial, reconecte o Facebook")
    token: str = await CredentialService(session, kek).reveal(account.credential_id)
    return token
