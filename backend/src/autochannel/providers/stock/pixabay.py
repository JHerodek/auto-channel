"""Adaptador Pixabay (vídeos, F3-T09). A chave vai na query (`key=`): nunca logue a URL.

Licença "Pixabay Content License": não exige atribuição. Variantes em
`hits[].videos.{large,medium,small,tiny}`; escolhe a de menor largura ≥ o perfil, ou a maior.
"""

import asyncio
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

BASE_URL = "https://pixabay.com"
LICENSE = "Pixabay Content License"
VARIANT_ORDER = ("large", "medium", "small", "tiny")
MAX_QUERY_CHARS = 100  # limite da API: acima disso ela responde 400


PREVIEW_ORDER = ("small", "tiny", "medium", "large")  # a prévia não precisa da maior


def thumbnail_url(hit: dict[str, Any]) -> str:
    """Miniatura: o campo `thumbnail` das variantes de `videos` (documentado pelo Pixabay).

    Sem esse campo devolve vazio: `picture_id` não consta na resposta de vídeos da API.
    """
    videos = hit.get("videos") or {}
    for name in PREVIEW_ORDER:
        value = videos.get(name)
        if isinstance(value, dict) and value.get("thumbnail"):
            return str(value["thumbnail"])
    return ""


def pick_variant(videos: dict[str, Any], min_width: int) -> dict[str, Any] | None:
    usable: list[dict[str, Any]] = []
    for name in VARIANT_ORDER:
        value = videos.get(name)
        if isinstance(value, dict) and value.get("url"):
            usable.append(value)
    if not usable:
        return None
    wide_enough = sorted((v for v in usable if v["width"] >= min_width), key=lambda v: v["width"])
    if wide_enough:
        return wide_enough[0]
    return max(usable, key=lambda v: v["width"])


class PixabayProvider:
    name = "pixabay"

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.api_key = api_key
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=BASE_URL, timeout=30.0, transport=self.transport)

    async def search(
        self,
        query: str,
        *,
        min_width: int,
        orientation: str,  # o Pixabay não filtra orientação; o composto cuida do corte
        per_page: int = 10,
    ) -> list[StockCandidate]:
        del orientation
        async with self._client() as client:
            try:
                response = await client.get(
                    "/api/videos/",
                    params={
                        "key": self.api_key,
                        "q": query[:MAX_QUERY_CHARS],
                        "per_page": per_page,
                    },
                )
            except httpx.TransportError as error:
                raise ProviderUnavailableError("falha de rede no Pixabay") from error
        if response.status_code == 429:
            raise RateLimitedError(None)
        if response.status_code in (401, 403):
            raise ProviderAuthError(str(response.status_code))
        if response.status_code >= 500:
            raise ProviderUnavailableError(str(response.status_code))
        if response.status_code >= 400:
            raise ProviderRequestError(f"Pixabay respondeu {response.status_code}")
        candidates: list[StockCandidate] = []
        for hit in response.json().get("hits", []):
            variant = pick_variant(hit.get("videos") or {}, min_width)
            if variant is None:
                continue
            candidates.append(
                StockCandidate(
                    external_id=str(hit["id"]),
                    preview_url=thumbnail_url(hit),
                    download_url=str(variant["url"]),
                    width=int(variant["width"]),
                    height=int(variant["height"]),
                    duration_s=float(hit.get("duration", 0)),
                    author=str(hit.get("user", "")),
                    page_url=str(hit.get("pageURL", "")),
                    license=LICENSE,
                    attribution_required=False,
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
                raise ProviderUnavailableError("falha de rede no download do Pixabay") from error
            finally:
                await asyncio.to_thread(handle.close)
        return dest
