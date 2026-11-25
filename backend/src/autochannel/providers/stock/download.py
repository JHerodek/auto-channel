"""Download de clipes de stock com o mesmo tratamento de erro da busca.

Status 4xx/5xx viram os erros de provedor tratados (429 → RateLimited, 401/403 → credencial),
nunca `httpx.HTTPStatusError`. As mensagens não carregam a URL: a do Pixabay pode ter a chave.
"""

import asyncio
from pathlib import Path

import httpx

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderRequestError,
    ProviderUnavailableError,
    RateLimitedError,
)


def retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None


def raise_for_download_status(response: httpx.Response, provider: str) -> None:
    status = response.status_code
    if status == 429:
        raise RateLimitedError(retry_after(response))
    if status in (401, 403):
        raise ProviderAuthError(f"{provider}: download recusado ({status})")
    if status >= 500:
        raise ProviderUnavailableError(f"{provider}: download falhou ({status})")
    if status >= 400:
        raise ProviderRequestError(f"{provider}: download respondeu {status}")


async def download_to_file(
    url: str, dest: Path, *, provider: str, transport: httpx.AsyncBaseTransport | None
) -> Path:
    """Baixa `url` para `dest`; em qualquer falha remove o arquivo parcial."""
    async with httpx.AsyncClient(timeout=120.0, transport=transport) as client:
        handle = await asyncio.to_thread(dest.open, "wb")
        try:
            async with client.stream("GET", url) as response:
                raise_for_download_status(response, provider)
                async for chunk in response.aiter_bytes():
                    await asyncio.to_thread(handle.write, chunk)
        except httpx.TransportError as error:
            await asyncio.to_thread(handle.close)
            await asyncio.to_thread(dest.unlink, True)
            # So o nome da classe: a mensagem do httpx pode citar a URL (e a chave do Pixabay).
            raise ProviderUnavailableError(
                f"{provider}: falha de rede no download ({type(error).__name__})"
            ) from None
        except BaseException:
            await asyncio.to_thread(handle.close)
            await asyncio.to_thread(dest.unlink, True)
            raise
        await asyncio.to_thread(handle.close)
    return dest
