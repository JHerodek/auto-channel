"""Armazenamento em disco local, com validação de chave e escrita atômica."""

import asyncio
import os
import shutil
from pathlib import Path, PurePosixPath

from autochannel.domain.errors import DomainError

COPY_BLOCK = 1024 * 1024


def _invalid_key(key: str) -> DomainError:
    return DomainError(
        code="storage.invalid_key",
        title="Chave de armazenamento inválida",
        status=400,
        detail="A chave precisa ser relativa e não pode sair da raiz do storage.",
    )


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def root(self) -> Path:
        """Pasta raiz do storage (também usada para arquivos temporários do mesmo disco)."""
        return self._root

    def _resolve(self, key: str) -> Path:
        """Recusa chave absoluta, vazia ou com `..`; confere que o resultado fica na raiz."""
        if not key or key.startswith(("/", "\\")) or "\\" in key:
            raise _invalid_key(key)
        parts = PurePosixPath(key).parts
        if any(part in ("..", "") for part in parts):
            raise _invalid_key(key)
        target = (self._root / key).resolve()
        if not target.is_relative_to(self._root):
            raise _invalid_key(key)
        return target

    def local_path(self, key: str) -> Path:
        return self._resolve(key)

    async def put_file(self, src: Path, key: str) -> None:
        destination = self._resolve(key)
        await asyncio.to_thread(_atomic_copy, src, destination)

    async def delete(self, key: str) -> None:
        self._resolve(key).unlink(missing_ok=True)

    async def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()


def _atomic_copy(src: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with src.open("rb") as reader, temporary.open("wb") as writer:
            shutil.copyfileobj(reader, writer, COPY_BLOCK)
            writer.flush()
            os.fsync(writer.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
