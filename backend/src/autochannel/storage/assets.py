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
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.run import ffprobe_json
from autochannel.storage.port import StorageBackend

ASSET_KINDS = frozenset(
    {
        "video",
        "image",
        "audio",
        "music",
        "font",
        "subtitle",
        "segment",
        "render",
        "thumbnail",
        "logo",
        "waveform",
    }
)
HASH_BLOCK = 1024 * 1024
SAFE_EXTENSION = re.compile(r"^\.[a-z0-9]{1,8}$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(HASH_BLOCK):
            digest.update(block)
    return digest.hexdigest()


def _size(path: Path) -> int:
    return path.stat().st_size


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)


PROBED_KINDS = frozenset({"video", "image", "audio", "music", "segment", "render", "thumbnail"})


async def probe_media(path: Path) -> tuple[float | None, int | None, int | None]:
    """(duração, largura, altura) pelo ffprobe. Arquivo que não é mídia devolve tudo nulo."""
    try:
        data = await ffprobe_json(path)
    except (RenderError, ValueError):
        return None, None, None
    fmt = data.get("format") or {}
    duration = float(fmt["duration"]) if fmt.get("duration") else None
    video = next((st for st in data.get("streams", []) if st.get("codec_type") == "video"), None)
    if video is None:
        return duration, None, None
    return duration, int(video["width"]), int(video["height"])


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
    Para mídia, duração e resolução vêm do ffprobe, quando o chamador não as passa.
    """
    if kind not in ASSET_KINDS:
        raise DomainError(code="asset.invalid_kind", title="Tipo de asset inválido", status=400)
    if kind in PROBED_KINDS and (duration_s is None or width is None or height is None):
        probed = await probe_media(src)
        duration_s = duration_s if duration_s is not None else probed[0]
        width = width if width is not None else probed[1]
        height = height if height is not None else probed[2]
    sha = await asyncio.to_thread(_sha256, src)
    existing = await session.scalar(
        select(Asset).where(Asset.project_id == project_id, Asset.sha256 == sha)
    )
    if existing is not None:
        if delete_source:
            await asyncio.to_thread(_remove, src)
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
        size_bytes=await asyncio.to_thread(_size, src),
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
        await asyncio.to_thread(_remove, src)
    return asset
