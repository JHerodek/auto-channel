"""Grava a conta conectada por OAuth e o segredo dela no cofre (TikTok, Instagram e Facebook).

Comum aos fluxos de `publishers/*/flow.py`: o segredo só entra cifrado pelo `CredentialService`,
a conta é criada ou reativada (mesmo `external_account_id` no projeto) e a conexão é auditada.
Nada aqui devolve ou registra o segredo.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.audit.service import LOCAL_ACTOR_ID, record
from autochannel.db.base import utcnow
from autochannel.db.models.social_account import SocialAccount
from autochannel.secrets.service import CredentialService, ScopeRef


async def connect_account(
    session: AsyncSession,
    vault: CredentialService,
    *,
    project_id: uuid.UUID,
    platform: str,
    external_account_id: str,
    display_name: str,
    secret: str,
    scopes: list[str],
    extra: dict[str, Any] | None = None,
) -> SocialAccount:
    """Cria ou reativa a conta do projeto e guarda `secret` cifrado (substituindo o anterior)."""
    now = utcnow()
    label = display_name or external_account_id
    account = await session.scalar(
        select(SocialAccount).where(
            SocialAccount.project_id == project_id,
            SocialAccount.platform == platform,
            SocialAccount.external_account_id == external_account_id,
        )
    )
    if account is None:
        account = SocialAccount(
            project_id=project_id,
            platform=platform,
            external_account_id=external_account_id,
            connected_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(account)
    if account.credential_id is not None:
        # Reconexão: o segredo anterior não serve mais; o novo ocupa o mesmo registro do cofre.
        await vault.replace(account.credential_id, secret)
    else:
        view = await vault.store(
            ScopeRef("project", project_id), platform, "oauth_token", label, secret, scopes=scopes
        )
        account.credential_id = view.id
    account.display_name = label
    account.scopes = scopes
    account.extra = {**(account.extra or {}), **(extra or {})}
    account.status = "connected"
    account.updated_at = now
    await session.flush()
    await record(
        session,
        actor_type="user",
        actor_id=LOCAL_ACTOR_ID,
        project_id=project_id,
        action="social_account.connect",
        entity="social_account",
        entity_id=external_account_id,
        now=now,
        after={"platform": platform},
    )
    return account
