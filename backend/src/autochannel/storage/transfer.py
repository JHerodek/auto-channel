"""Porta `TransferStore`: área de troca com agentes e Lambda (F6).

Não substitui `StorageBackend`: o storage principal continua local (ARQUITETURA §2.4).
Aqui ficam só insumos e saídas temporárias de render remoto, e os backups do Litestream.
"""

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from autochannel.domain.errors import DomainError

_NAME_RE = re.compile(r"^[a-z0-9_.-]{1,120}$")
ALLOWED_PREFIXES = ("render/", "backup/")


@dataclass(frozen=True)
class ObjectInfo:
    size_bytes: int
    sha256: str | None  # do metadado, quando houver


class TransferStore(Protocol):
    async def upload(self, src: Path, key: str, *, tags: dict[str, str] | None = None) -> None: ...

    async def download(self, key: str, dest: Path) -> None: ...

    async def presign_get(self, key: str, *, expires_s: int = 900) -> str: ...

    async def presign_put(
        self, key: str, *, expires_s: int = 900, content_type: str | None = None
    ) -> str: ...

    async def head(self, key: str) -> ObjectInfo | None: ...

    async def set_tags(self, key: str, tags: dict[str, str]) -> None: ...

    async def delete(self, key: str) -> None: ...


def transfer_key(project_id: uuid.UUID, job_id: uuid.UUID, name: str) -> str:
    """Chave `render/<project>/<job>/<name>`. `name` só com `[a-z0-9_.-]`, sem `..`."""
    if not _NAME_RE.fullmatch(name) or ".." in name or name.startswith("."):
        raise DomainError(
            code="storage.invalid_name",
            title="Nome de arquivo inválido na área de troca",
            status=400,
            detail="Use só letras minúsculas, números, '_', '.' e '-'.",
        )
    return f"render/{project_id}/{job_id}/{name}"
