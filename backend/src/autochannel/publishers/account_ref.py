"""Dados da conta que os provedores de token precisam, sem depender de uma sessão aberta (F5-T28).

Um `SocialAccount` carregado numa sessão expira quando a transação termina; ler um atributo dele
depois disso falha. Os provedores no modo "sem sessão" recebem este retrato, copiado enquanto a
sessão ainda valia, e abrem sessões curtas só para o cofre.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol


class TokenAccount(Protocol):
    """O que um provedor de token lê da conta. `SocialAccount` e `AccountRef` cumprem."""

    @property
    def id(self) -> uuid.UUID: ...

    @property
    def project_id(self) -> uuid.UUID: ...

    @property
    def platform(self) -> str: ...

    @property
    def credential_id(self) -> uuid.UUID | None: ...

    @property
    def status(self) -> str: ...

    @property
    def extra(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class AccountRef:
    id: uuid.UUID
    project_id: uuid.UUID
    platform: str
    credential_id: uuid.UUID | None
    status: str = "connected"
    extra: dict[str, Any] = field(default_factory=dict)


def ref_of(account: TokenAccount) -> AccountRef:
    """Copia os campos agora, enquanto a conta ainda está carregada na sessão."""
    return AccountRef(
        id=account.id,
        project_id=account.project_id,
        platform=account.platform,
        credential_id=account.credential_id,
        status=account.status,
        extra=dict(account.extra or {}),
    )
