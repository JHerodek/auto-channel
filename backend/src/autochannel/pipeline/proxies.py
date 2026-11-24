"""Job `proxy.build` (F3-T14): proxy 360p, sprite de miniaturas e forma de onda do editor.

Baixa prioridade (não compete com o render). Cada saída é idempotente pelo hash do insumo: se o
derivado já existe, não refaz. Os arquivos são `retention="ephemeral"` (somem com a limpeza).

Payload:
- `{"production_id", "asset_id"}`: proxy e sprite de um clipe de vídeo;
- `{"production_id", "audio_asset_id"}`: forma de onda do áudio mestre.
"""

import asyncio
import json
import shutil
import struct
import tempfile
import uuid
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.proxies import (
    THUMB_HEIGHT,
    THUMB_INTERVAL_S,
    build_proxy_command,
    build_thumbnails_command,
    derived_hash,
    waveform_from_samples,
)
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

WAVE_SAMPLE_RATE = 8000
PROXY_KEY = "proxy_hash"
SPRITE_KEY = "sprite_hash"
WAVE_KEY = "waveform_hash"


@job_handler("proxy.build")
async def build_proxies(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Gera o que falta para um clipe ou para o áudio mestre. Repetir não refaz nada."""
    production_id = uuid.UUID(str(payload["production_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        project_id = project.id

    if payload.get("audio_asset_id"):
        audio_id = uuid.UUID(str(payload["audio_asset_id"]))
        waveform = await _waveform_asset(ctx, storage, project_id, audio_id)
        return {"waveform_asset_id": str(waveform)}

    asset_id = uuid.UUID(str(payload["asset_id"]))
    proxy_id, sprite_id = await _clip_outputs(ctx, storage, project_id, asset_id)
    return {"proxy_asset_id": str(proxy_id), "sprite_asset_id": str(sprite_id)}


async def _load_source(
    session: AsyncSession, project_id: uuid.UUID, asset_id: uuid.UUID, kind: str
) -> Asset:
    asset = await session.get(Asset, asset_id)
    if asset is None or asset.project_id != project_id or asset.kind != kind:
        raise PermanentError("asset.not_found", f"asset {kind} não existe neste projeto")
    return asset


async def _find_derived(
    session: AsyncSession, project_id: uuid.UUID, field: str, digest: str
) -> uuid.UUID | None:
    return await session.scalar(
        select(Asset.id).where(
            Asset.project_id == project_id,
            Asset.source[field].as_string() == digest,
        )
    )


async def _clip_outputs(
    ctx: JobContext, storage: LocalStorage, project_id: uuid.UUID, asset_id: uuid.UUID
) -> tuple[uuid.UUID, uuid.UUID]:
    async with ctx.session_factory() as session:
        source = await _load_source(session, project_id, asset_id, "video")
        sha, key = source.sha256, source.storage_key
        proxy_digest = derived_hash(sha, "proxy360")
        sprite_digest = derived_hash(sha, f"sprite{THUMB_HEIGHT}")
        proxy_id = await _find_derived(session, project_id, PROXY_KEY, proxy_digest)
        sprite_id = await _find_derived(session, project_id, SPRITE_KEY, sprite_digest)

    if proxy_id is None:
        proxy_id = await _make_proxy(ctx, storage, project_id, asset_id, key, proxy_digest)
    if sprite_id is None:
        sprite_id = await _make_sprite(ctx, storage, project_id, asset_id, key, sprite_digest)
    return proxy_id, sprite_id


async def _make_proxy(
    ctx: JobContext,
    storage: LocalStorage,
    project_id: uuid.UUID,
    asset_id: uuid.UUID,
    key: str,
    digest: str,
) -> uuid.UUID:
    work = await _work_dir(storage.root)
    try:
        proxy = work / "proxy.mp4"
        await run_checked(
            build_proxy_command(str(storage.local_path(key)), str(proxy)),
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
                source={"proxy_of": str(asset_id), PROXY_KEY: digest},
                retention="ephemeral",
                delete_source=True,
            )
            await session.commit()
            return asset.id
    finally:
        await asyncio.to_thread(shutil.rmtree, work, True)


async def _make_sprite(
    ctx: JobContext,
    storage: LocalStorage,
    project_id: uuid.UUID,
    asset_id: uuid.UUID,
    key: str,
    digest: str,
) -> uuid.UUID:
    work = await _work_dir(storage.root)
    try:
        thumbs = await thumbnails_for(storage.local_path(key), work / "thumbs")
        sheet = work / "sprite.jpg"
        width, height = await asyncio.to_thread(_stitch, thumbs, sheet)
        manifest = {"interval_s": THUMB_INTERVAL_S, "w": width, "h": height, "count": len(thumbs)}
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                sheet,
                "thumbnail",
                source={"sprite_of": str(asset_id), SPRITE_KEY: digest, "manifest": manifest},
                retention="ephemeral",
                delete_source=True,
                duration_s=0.0,
                width=width,
                height=height,
            )
            await session.commit()
            return asset.id
    finally:
        await asyncio.to_thread(shutil.rmtree, work, True)


async def _waveform_asset(
    ctx: JobContext, storage: LocalStorage, project_id: uuid.UUID, audio_id: uuid.UUID
) -> uuid.UUID:
    async with ctx.session_factory() as session:
        source = await _load_source(session, project_id, audio_id, "audio")
        digest = derived_hash(source.sha256, "waveform")
        existing = await _find_derived(session, project_id, WAVE_KEY, digest)
        key = source.storage_key
    if existing is not None:
        return existing
    work = await _work_dir(storage.root)
    try:
        wave = await waveform_for(storage.local_path(key))
        out = work / "waveform.json"
        await asyncio.to_thread(out.write_text, json.dumps(wave), "utf-8")
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                out,
                "waveform",
                source={"waveform_of": str(audio_id), WAVE_KEY: digest},
                retention="ephemeral",
                delete_source=True,
            )
            await session.commit()
            return asset.id
    finally:
        await asyncio.to_thread(shutil.rmtree, work, True)


async def _work_dir(root: Path) -> Path:
    return Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="proxy-", dir=root))


def _stitch(thumbs: list[Path], out: Path) -> tuple[int, int]:
    """Junta as miniaturas numa tira horizontal JPEG. Devolve (largura, altura) da tira."""
    if not thumbs:
        raise PermanentError("proxy.no_frames", "o clipe não tem quadros para miniaturas")
    images = [Image.open(path).convert("RGB") for path in thumbs]
    try:
        width = sum(image.width for image in images)
        height = max(image.height for image in images)
        sheet = Image.new("RGB", (width, height))
        x = 0
        for image in images:
            sheet.paste(image, (x, 0))
            x += image.width
        sheet.save(out, "JPEG", quality=80)
        return width, height
    finally:
        for image in images:
            image.close()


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
