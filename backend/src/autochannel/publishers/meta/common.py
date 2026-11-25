"""Partes que o Instagram e o Facebook compartilham (F5-T32): ids da Graph e envio em blocos."""

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path

from autochannel.jobs.errors import PermanentError

STREAM_BLOCK_BYTES = 1024 * 1024  # o arquivo vai em blocos de 1 MB, nunca inteiro em memória
_NUMERIC_ID = re.compile(r"^[0-9]{1,32}$")  # ASCII: `\d` também aceitaria dígitos Unicode


def require_numeric_id(value: str, code: str) -> None:
    """Ids da Graph entram no caminho da URL: só dígitos, para o token não ir a outro endpoint."""
    if not _NUMERIC_ID.fullmatch(value):
        raise PermanentError(code, "identificador da Meta com formato inválido")


async def stream_file(path: Path, block_bytes: int = STREAM_BLOCK_BYTES) -> AsyncIterator[bytes]:
    """Lê o arquivo em blocos fora do loop de eventos: nunca materializa o vídeo inteiro."""
    source = await asyncio.to_thread(path.open, "rb")
    try:
        while chunk := await asyncio.to_thread(source.read, block_bytes):
            yield chunk
    finally:
        await asyncio.to_thread(source.close)
