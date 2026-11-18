"""Ingestão de assets com deduplicação por SHA-256 dentro do projeto (ARQUITETURA §4.7)."""

import asyncio
import hashlib
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.domain.errors import DomainError
from autochannel.storage.port import StorageBackend

ASSET_KINDS = frozenset(
    {"video", "image", "audio", "music", "font", "subtitle", "segment", "render", "thumbnail", "logo"}
)
HASH_BLOCK = 1024 * 1024
SAFE_EXTENSION = re.compile(r"^\.[a-z0-9]{1,8}$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(HASH_BLOCK):
            digest.update(block)
    return digest.hexdigest()


def storage_key(project_id: uuid.UUID, kind: str, sha: str, ext: str) -> str:
    return f"projects/{project_id}/{kind}/{sha[:2]}/{sha}{ext}"


async def ingest(
    session: AsyncSession,
    storage: StorageBackend,
    project_id: uuid.UUID,
    src: Path,
    kind: str,
    *,
    source: dict[str, Any] | None = None,
    retention: str = "permanent",
    delete_source: bool = False,
    duration_s: float | None = None,
    width: int | None = None,
    height: int | None = None,
) -> Asset:
    """Grava `src` como asset do projeto. Se o mesmo conteúdo já existe, devolve o existente.

    `delete_source=True` apaga o arquivo de origem (temporário) em qualquer dos dois casos.
    # TODO(F1-T12): preencher duration/width/height sozinho com ffprobe quando o helper existir.
    """
    if kind not in ASSET_KINDS:
        raise DomainError(code="asset.invalid_kind", title="Tipo de asset inválido", status=400)
    sha = await asyncio.to_thread(_sha256, src)
    existing = await session.scalar(
        select(Asset).where(Asset.project_id == project_id, Asset.sha256 == sha)
    )
    if existing is not None:
        if delete_source:
            src.unlink(missing_ok=True)
        return existing

    ext = src.suffix.lower()
    ext = ext if SAFE_EXTENSION.match(ext) else ""
    key = storage_key(project_id, kind, sha, ext)
    await storage.put_file(src, key)
    now = utcnow()
    asset = Asset(
        project_id=project_id,
        kind=kind,
        storage_backend="local",
        storage_key=key,
        mime=mimetypes.guess_type(src.name)[0] or "application/octet-stream",
        size_bytes=src.stat().st_size,
        sha256=sha,
        duration_s=duration_s,
        width=width,
        height=height,
        source=source or {},
        retention=retention,
        created_at=now,
        updated_at=now,
    )
    session.add(asset)
    await session.flush()
    if delete_source:
        src.unlink(missing_ok=True)
    return asset
