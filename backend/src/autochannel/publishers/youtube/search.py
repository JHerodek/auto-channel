"""Cliente do YouTube Data API `search.list` para a fonte de palavras-chave (F4-T04).

Cada chamada custa 100 unidades da cota `YOUTUBE` (publishers/quota.py, operação `search.list`);
quem chama reserva a cota antes. Só os títulos dos vídeos voltam: o resto da resposta é ignorado.
"""

from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube.comments import send_authorized
from autochannel.publishers.youtube.upload import UploadAuth

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
MAX_RESULTS = 50


def parse_titles(payload: dict[str, Any]) -> list[str]:
    """Títulos não vazios dos itens, na ordem da resposta."""
    titles: list[str] = []
    for item in payload.get("items") or []:
        title = (item.get("snippet") or {}).get("title")
        if isinstance(title, str) and title.strip():
            titles.append(title.strip())
    return titles


def _reason(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return str(response.status_code)


def raise_for_search(response: httpx.Response) -> None:
    """Traduz erro do `search.list` para a exceção que o job entende."""
    code = response.status_code
    if code == 401:
        raise PermanentError("youtube.search_auth", "token recusado pelo YouTube")
    if code == 403 and _reason(response) == "quotaExceeded":
        raise RetryableError("youtube.search_quota", "cota diária do YouTube esgotada")
    if code == 403:
        raise PermanentError("youtube.search_forbidden", "YouTube recusou a busca")
    if code == 429:
        raise RetryableError("youtube.search_rate_limited", "YouTube respondeu 429")
    if code >= 500:
        raise RetryableError("youtube.search_unavailable", f"YouTube respondeu {code}")
    raise PermanentError("youtube.search_rejected", f"YouTube recusou a busca ({code})")


async def search_titles(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    *,
    query: str,
    language: str,
    limit: int,
) -> list[str]:
    """Títulos dos vídeos mais relevantes para `query` (até `limit`, no máximo 50)."""
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "order": "relevance",
        "maxResults": str(min(max(limit, 1), MAX_RESULTS)),
        "relevanceLanguage": (language[:2] or "pt").lower(),
    }
    response = await send_authorized(client, auth, "GET", SEARCH_URL, params=params)
    if response.status_code != 200:
        raise_for_search(response)
    return parse_titles(response.json())
