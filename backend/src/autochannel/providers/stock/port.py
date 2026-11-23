"""Porta `StockMediaProvider`: busca e download de clipes de banco de mídia (stock)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

STOCK_RATE_KEY = "pexels:default"  # jobs que chamam o banco de mídia passam por este limitador


@dataclass(frozen=True)
class StockCandidate:
    external_id: str
    preview_url: str
    download_url: str  # já é a variante escolhida para o perfil de render
    width: int
    height: int
    duration_s: float
    author: str
    page_url: str
    license: str  # texto curto, ex.: "Pexels License"
    attribution_required: bool
    provider: str = ""  # quem devolveu o candidato; o composto baixa pelo mesmo provedor


class StockMediaProvider(Protocol):
    name: str

    async def search(
        self,
        query: str,
        *,
        min_width: int,
        orientation: str,
        per_page: int = 10,
    ) -> list[StockCandidate]: ...

    async def download(self, candidate: StockCandidate, dest: Path) -> Path: ...
