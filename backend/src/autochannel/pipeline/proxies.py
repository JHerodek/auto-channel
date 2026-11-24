"""Job `proxy.build` (F3-T14): proxies 360p, sprite de miniaturas e forma de onda do editor.

Baixa prioridade (não compete com o render). Idempotente por hash do asset: se o proxy desse
asset já existe, não refaz. Os arquivos são `retention="ephemeral"` (somem com a limpeza).
"""

import asyncio
import shutil
import struct
import tempfile
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.proxies import (
    build_proxy_command,
    build_thumbnails_command,
    proxy_hash,
    waveform_from_samples,
)
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

WAVE_SAMPLE_RATE = 8000


@job_handler("proxy.build")
async def build_proxies(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Um proxy por clipe da produção (ou do `asset_id` pedido). Repetir não refaz."""
    production_id = uuid.UUID(str(payload["production_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        asset_id = payload.get("asset_id")
        query = select(Asset).where(Asset.project_id == project.id, Asset.kind == "video")
        if asset_id:
            query = query.where(Asset.id == uuid.UUID(str(asset_id)))
        assets = (await session.execute(query)).scalars().all()
        sources = [(a.id, a.sha256, a.storage_key) for a in assets]
        project_id = project.id

    made: list[str] = []
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    for asset_id_value, sha, key in sources:
        digest = proxy_hash(sha)
        async with ctx.session_factory() as session:
            existing = await session.scalar(
                select(Asset.id).where(
                    Asset.project_id == project_id,
                    Asset.source["proxy_hash"].as_string() == digest,
                )
            )
        if existing is not None:
            continue  # idempotente: o proxy desse asset já existe
        work = Path(
            await asyncio.to_thread(tempfile.mkdtemp, prefix="proxy-", dir=ctx.storage_root)
        )
        try:
            source_path = storage.local_path(key)
            proxy = work / "proxy.mp4"
            await run_checked(
                build_proxy_command(str(source_path), str(proxy)),
                timeout_s=900,
                binary=ffmpeg_path(),
            )
            async with ctx.session_factory() as session:
                asset = await ingest(
                    session,
                    storage,
                    project_id,
                    proxy,
                    "video",
                    source={"proxy_of": str(asset_id_value), "proxy_hash": digest},
                    retention="ephemeral",
                    delete_source=True,
                )
                await session.commit()
                made.append(str(asset.id))
        finally:
            await asyncio.to_thread(shutil.rmtree, work, True)
    return {"proxies": made, "checked_at": utcnow().isoformat()}


async def thumbnails_for(source: Path, out_dir: Path) -> list[Path]:
    """Miniaturas de 1 por segundo em sequência JPEG (F3-T14, passo 2)."""
    await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
    pattern = out_dir / "thumb_%03d.jpg"
    await run_checked(
        build_thumbnails_command(str(source), str(pattern)),
        timeout_s=300,
        binary=ffmpeg_path(),
    )
    return await asyncio.to_thread(lambda: sorted(out_dir.glob("thumb_*.jpg")))


async def waveform_for(master: Path) -> dict[str, object]:
    """Forma de onda do áudio mestre: PCM mono 8 kHz lido em blocos (sem numpy)."""
    raw = await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(master),
            "-ac",
            "1",
            "-ar",
            str(WAVE_SAMPLE_RATE),
            "-f",
            "s16le",
            "-",
        ],
        timeout_s=600,
        binary=ffmpeg_path(),
    )
    data = raw.stdout
    count = len(data) // 2
    samples = list(struct.unpack(f"<{count}h", data[: count * 2]))
    return waveform_from_samples(samples, WAVE_SAMPLE_RATE)
