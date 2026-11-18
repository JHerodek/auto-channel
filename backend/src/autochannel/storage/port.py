"""Porta `StorageBackend`: onde ficam os arquivos de mídia. Local agora; S3 na F6."""

from pathlib import Path
from typing import Protocol


class StorageBackend(Protocol):
    async def put_file(self, src: Path, key: str) -> None:
        """Copia `src` para `key` de forma atômica (nunca deixa destino parcial)."""
        ...

    def local_path(self, key: str) -> Path:
        """Caminho local do arquivo. Só o LocalStorage tem; o S3 baixa antes (F6)."""
        ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...
