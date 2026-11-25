"""Área de troca com agentes e Lambda (F6-T02). Não substitui o `LocalStorage` (ARQUITETURA §2.4).

Chaves no formato `render/<project_id>/<job_id>/<name>`.
O prefixo `backup/` é reservado ao Litestream.
"""

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from autochannel.domain.errors import DomainError

NAME_RE: Final = re.compile(r"^[a-z0-9_.-]{1,128}$")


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
    """Ex.: `render/<p>/<j>/input0.mp4`. O nome nunca tem `/` nem `..`."""
    if not NAME_RE.match(name) or ".." in name:
        raise DomainError(
            code="storage.invalid_key",
            title="Nome de arquivo de transferência inválido",
            status=422,
        )
    return f"render/{project_id}/{job_id}/{name}"
