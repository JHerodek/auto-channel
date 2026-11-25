"""Páginas do Facebook à espera da escolha do usuário (F5-T33).

Depois do consentimento, o `FacebookFlow` não conecta nenhuma Página: guarda a lista (com o token de
cada uma) **cifrada no cofre** como um segredo pendente do projeto, e o usuário escolhe uma no app.
A validade (10 min) vai **dentro do payload** cifrado e é conferida a cada leitura. Há no máximo uma
pendência por projeto: uma conexão nova substitui a anterior. Nada aqui devolve ou registra token.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from autochannel.publishers.facebook.auth import PageToken
from autochannel.secrets.service import CredentialService, ScopeRef

PENDING_PROVIDER: Final = "facebook_pending_pages"
PENDING_KIND: Final = "pending_selection"
PENDING_TTL: Final = timedelta(minutes=10)


@dataclass(frozen=True)
class PendingPages:
    pages: list[PageToken] = field(repr=False)  # os tokens nunca aparecem em log ou repr
    expires_at: datetime


async def _ids(vault: CredentialService, project_id: uuid.UUID) -> list[uuid.UUID]:
    views = await vault.list_for(ScopeRef("project", project_id))
    return [view.id for view in views if view.provider == PENDING_PROVIDER]


async def clear_pending(vault: CredentialService, project_id: uuid.UUID) -> None:
    """Apaga a pendência do projeto (idempotente), com os tokens de todas as Páginas."""
    for credential_id in await _ids(vault, project_id):
        await vault.delete(credential_id)


async def store_pending(
    vault: CredentialService,
    project_id: uuid.UUID,
    pages: list[PageToken],
    *,
    now: datetime | None = None,
) -> datetime:
    """Guarda a lista cifrada, substituindo a pendência anterior; devolve a validade."""
    expires_at = (now or datetime.now(UTC)) + PENDING_TTL
    await clear_pending(vault, project_id)
    payload = json.dumps(
        {
            "expires_at": expires_at.isoformat(),
            "pages": [
                {"page_id": p.page_id, "name": p.name, "access_token": p.access_token}
                for p in pages
            ],
        }
    )
    await vault.store(
        ScopeRef("project", project_id),
        PENDING_PROVIDER,
        PENDING_KIND,
        "Páginas do Facebook pendentes",
        payload,
    )
    return expires_at


def _parse(payload: str) -> PendingPages | None:
    try:
        data: dict[str, Any] = json.loads(payload)
        expires_at = datetime.fromisoformat(str(data["expires_at"]))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        pages = [
            PageToken(str(p["page_id"]), str(p.get("name", "")), str(p["access_token"]))
            for p in data["pages"]
        ]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return PendingPages(pages=pages, expires_at=expires_at)


async def load_pending(
    vault: CredentialService, project_id: uuid.UUID, *, now: datetime | None = None
) -> PendingPages | None:
    """A pendência válida do projeto. Expirada ou ilegível é apagada e vira `None`."""
    ids = await _ids(vault, project_id)
    if not ids:
        return None
    pending = _parse(await vault.reveal(ids[-1]))
    if pending is None or pending.expires_at <= (now or datetime.now(UTC)):
        await clear_pending(vault, project_id)
        return None
    return pending
