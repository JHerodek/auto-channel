"""Porta `OAuthFlow`: como cada rede troca o `code` por tokens (ADR-013, F5-T03).

O callback genérico (`api/oauth/relay.py`) valida o `state` e consome o pedido; depois entrega o
`code` ao fluxo da plataforma. Cada rede implementa a sua troca (TikTok, Meta e X nos passos das
F5-T04, T05, T07 e T09). Sem fluxo registrado, a plataforma responde 409 e o `state` não é gasto.
"""

import uuid
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession


class OAuthFlow(Protocol):
    """Contrato: a troca usa o `code_verifier` (PKCE). Sem PKCE, a segurança fica só no `state`.

    A mensagem devolvida vai para a página de retorno: não inclua a resposta bruta do provedor
    (ela pode trazer dados sensíveis); mensagens curtas, em pt-BR, sem tokens.
    """

    async def complete(
        self,
        session: AsyncSession,
        *,
        project_id: uuid.UUID,
        code: str,
        code_verifier: str,
    ) -> str:
        """Troca o código, guarda a conta e devolve a mensagem para a página de retorno."""
        ...
