"""Fluxo de conexão do TikTok: troca o `code` (PKCE) e guarda a conta (F5-T27).

O `redirect_uri` da troca é o mesmo do início (o relay HTTPS, vindo da configuração). O refresh
token vai direto para o cofre; o access token é descartado (cada publicação renova; `tokens.py`).
"""

import uuid
from collections.abc import Callable

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.oauth_account import connect_account
from autochannel.publishers.tiktok.auth import PLATFORM, TikTokRevokedError, exchange_code
from autochannel.publishers.tiktok.tokens import load_client
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService

logger = structlog.get_logger()
# TODO(F5-T26): sem endpoint verificado para o nome do perfil; o rótulo é genérico até lá.
DEFAULT_LABEL = "Conta TikTok"


class TikTokFlow:
    def __init__(
        self,
        *,
        kek: KekProvider,
        redirect_uri: Callable[[], str],
        transport: Callable[[], httpx.AsyncBaseTransport | None],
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
        client = await load_client(session, self._kek, project_id)
        try:
            tokens = await exchange_code(
                client=client,
                code=code,
                redirect_uri=self._redirect_uri(),
                code_verifier=code_verifier,
                transport=self._transport(),
            )
        except (PermanentError, RetryableError, TikTokRevokedError, httpx.HTTPError) as error:
            # Texto fixo na página; só o tipo do erro vai ao log (a mensagem pode citar o provedor).
            logger.warning("oauth.tiktok.exchange_failed", error_type=type(error).__name__)
            raise DomainError(
                code="oauth.exchange_failed",
                title="Conexão não concluída",
                status=400,
                detail="O TikTok não concluiu a conexão. Inicie de novo pelo app.",
            ) from error
        if not tokens.open_id:
            raise DomainError(
                code="oauth.account_missing",
                title="Conexão não concluída",
                status=400,
                detail="O TikTok não informou a conta conectada. Inicie de novo pelo app.",
            )
        scopes = [item for item in tokens.scope.split(",") if item]
        await connect_account(
            session,
            CredentialService(session, self._kek),
            project_id=project_id,
            platform=PLATFORM,
            external_account_id=tokens.open_id,
            display_name=DEFAULT_LABEL,
            secret=tokens.refresh_token,
            scopes=scopes,
        )
        return "A conta do TikTok foi conectada."
