"""Composto de stock (F3-T09): busca em vários provedores e junta os candidatos.

Se um provedor falha (limite, rede, chave), os outros respondem. Só falha se todos falharem.
O download vai para o provedor que devolveu o candidato.
"""

from pathlib import Path

import httpx

from autochannel.jobs.errors import PermanentError
from autochannel.providers.llm.errors import LLMError
from autochannel.providers.stock.port import StockCandidate, StockMediaProvider


class MultiStockProvider:
    name = "multi"

    def __init__(self, providers: list[StockMediaProvider]) -> None:
        if not providers:
            raise PermanentError("stock.no_provider", "nenhum banco de mídia configurado")
        self.providers = providers

    async def search(
        self,
        query: str,
        *,
        min_width: int,
        orientation: str,
        per_page: int = 10,
    ) -> list[StockCandidate]:
        found: list[StockCandidate] = []
        last_error: Exception | None = None
        for provider in self.providers:
            try:
                found.extend(
                    await provider.search(
                        query, min_width=min_width, orientation=orientation, per_page=per_page
                    )
                )
            except (
                LLMError,
                httpx.HTTPError,
            ) as error:  # limite, 4xx, rede ou chave: os outros seguem
                last_error = error
        if not found and last_error is not None:
            raise last_error
        return found

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        for provider in self.providers:
            if candidate.provider in ("", provider.name):
                return await provider.download(candidate, dest)
        raise PermanentError("stock.unknown_provider", "candidato de um provedor não configurado")
