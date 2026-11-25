"""Adaptador Pexels (vídeos). A chave vai no cabeçalho `Authorization`, sem `Bearer`.

Escolha de variante: a de menor largura que seja ≥ a largura do perfil; se nenhuma, a maior.
Assim o 4K nunca entra num render 720p. Campos conferidos na documentação do Pexels; a
resposta real só é validada com uma chave de verdade (ainda não criada).
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderRequestError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.stock.port import StockCandidate

BASE_URL = "https://api.pexels.com"
LICENSE = "Pexels License"


def pick_variant(files: list[dict[str, Any]], min_width: int) -> dict[str, Any] | None:
    """Menor largura ≥ `min_width`; se não houver, a maior disponível."""
    usable = [f for f in files if isinstance(f.get("width"), int) and f.get("link")]
    if not usable:
        return None
    wide_enough = sorted((f for f in usable if f["width"] >= min_width), key=lambda f: f["width"])
    if wide_enough:
        return wide_enough[0]
    return max(usable, key=lambda f: f["width"])


@dataclass
class PexelsProvider:
    api_key: str
    transport: httpx.AsyncBaseTransport | None = None
    name: str = "pexels"

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": self.api_key},
            timeout=30.0,
            transport=self.transport,
        )

    async def search(
        self,
        query: str,
        *,
        min_width: int,
        orientation: str,
        per_page: int = 10,
    ) -> list[StockCandidate]:
        async with self._client() as client:
            try:
                response = await client.get(
                    "/videos/search",
                    params={"query": query, "orientation": orientation, "per_page": per_page},
                )
            except httpx.TransportError as error:
                raise ProviderUnavailableError(str(error)) from error
        if response.status_code == 429:
            raise RateLimitedError(_retry_after(response))
        if response.status_code in (401, 403):
            raise ProviderAuthError(str(response.status_code))
        if response.status_code >= 500:
            raise ProviderUnavailableError(str(response.status_code))
        if response.status_code >= 400:
            raise ProviderRequestError(f"Pexels respondeu {response.status_code}")
        candidates: list[StockCandidate] = []
        for video in response.json().get("videos", []):
            variant = pick_variant(video.get("video_files", []), min_width)
            if variant is None:
                continue
            user = video.get("user") or {}
            candidates.append(
                StockCandidate(
                    external_id=str(video["id"]),
                    preview_url=str(video.get("image", "")),
                    download_url=str(variant["link"]),
                    width=int(variant["width"]),
                    height=int(variant["height"]),
                    duration_s=float(video.get("duration", 0)),
                    author=str(user.get("name", "")),
                    page_url=str(video.get("url", "")),
                    license=LICENSE,
                    attribution_required=True,
                    provider=self.name,
                )
            )
        return candidates

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        async with httpx.AsyncClient(timeout=120.0, transport=self.transport) as client:
            handle = await asyncio.to_thread(dest.open, "wb")
            try:
                async with client.stream("GET", candidate.download_url) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        await asyncio.to_thread(handle.write, chunk)
            except httpx.TransportError as error:
                await asyncio.to_thread(handle.close)
                await asyncio.to_thread(dest.unlink, True)
                raise ProviderUnavailableError(str(error)) from error
            finally:
                await asyncio.to_thread(handle.close)
        return dest


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None
