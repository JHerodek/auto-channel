"""Job `render.assemble`: monta os segmentos de um render com o áudio mestre (F1-T19).

Só roda quando todos os segmentos de cena estão prontos (`render.status == "segments_done"`).
Monta fora da sessão do banco, grava o MP4 como asset `render` e aplica `render_ready` para a
produção ir a `REVIEW`. Uma falha de duração (`render.av_drift`) é permanente: não adianta repetir.
"""

import asyncio
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline import productions as production_service
from autochannel.render.assemble import ASSEMBLE_TIMEOUT_S, assemble
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.junctions import build_montage
from autochannel.render.timeline import Timeline, VideoCut
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage


async def _has_rows(session: AsyncSession, model: Any, production_id: uuid.UUID) -> bool:
    count = await session.scalar(
        select(func.count()).select_from(model).where(model.production_id == production_id)
    )
    return bool(count)


async def _retire_previous_range_outputs(
    session: AsyncSession,
    production_id: uuid.UUID,
    keep_render_id: uuid.UUID,
) -> list[str]:
    """Solta o MP4 dos trechos anteriores da produção. Devolve as chaves para apagar depois do
    commit (se a gravação falhar, o registro continua apontando para um arquivo que existe)."""
    previous = (
        await session.scalars(
            select(Render).where(
                Render.production_id == production_id,
                Render.variant == "range",
                Render.id != keep_render_id,
                Render.output_asset_id.is_not(None),
            )
        )
    ).all()
    keys: list[str] = []
    for old in previous:
        asset = await session.get(Asset, old.output_asset_id)
        if asset is not None:
            keys.append(asset.storage_key)
        old.output_asset_id = None
    return keys


@job_handler("render.assemble")
async def assemble_render(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    render_id = uuid.UUID(str(payload["render_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura: segmentos em ordem da timeline, áudio mestre e perfil
    async with ctx.session_factory() as session:
        render = await session.get(Render, render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        if render.status == "done" and render.output_asset_id is not None:
            return {"cached": True, "render_id": str(render_id)}
        if render.status != "segments_done":
            raise PermanentError("render.segments_pending", "os segmentos ainda não estão prontos")

        # Cenas aparadas e junções, na ordem da montagem (F3-T13).
        expected = len(build_montage(Timeline.model_validate(render.timeline)))
        segments = list(
            (
                await session.execute(
                    select(RenderSegment)
                    .where(
                        RenderSegment.render_id == render.id,
                        RenderSegment.status == "done",
                    )
                    .order_by(RenderSegment.position)
                )
            )
            .scalars()
            .all()
        )
        if len(segments) != expected:
            raise PermanentError("render.segments_missing", "faltam segmentos para montar")
        segment_paths: list[Path] = []
        for segment in segments:
            if segment.asset_id is None:
                raise PermanentError("render.segments_missing", "segmento sem arquivo")
            asset = await session.get(Asset, segment.asset_id)
            if asset is None:
                raise PermanentError("render.segments_missing", "arquivo de segmento sumiu")
            segment_paths.append(storage.local_path(asset.storage_key))

        audio_id = uuid.UUID(str(render.timeline["audio"]["asset_id"]))
        audio = await session.get(Asset, audio_id)
        if audio is None:
            raise PermanentError("render.audio_missing", "o áudio mestre sumiu")
        audio_path = storage.local_path(audio.storage_key)
        profile = render.timeline["profile"]
        fps = int(profile["fps"])
        width, height = int(profile["width"]), int(profile["height"])
        # o trecho alargado por transição tem mais quadros que o pedido: o MP4 mostra só o pedido
        shown = render.timeline.get("video_cut")
        shown_frames = int(shown["frames"]) if shown else int(render.timeline["total_frames"])
        duration_s = shown_frames / fps
        project_id, production_id = render.project_id, render.production_id
        is_range = render.variant == "range"

    # 2) montagem fora da sessão; o FFmpeg não pode segurar a transação
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="assemble-", dir=ctx.storage_root))
    started = time.monotonic()
    try:
        out = work_dir / f"render-{uuid.uuid4().hex}.mp4"
        cut = render.timeline["audio"]
        if cut.get("cut_duration_s") is not None:
            # trecho: corta o mestre com precisão de amostra (-ss/-t depois do -i) antes de montar
            cut_audio = work_dir / "audio-cut.flac"
            await run_checked(
                [
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(audio_path),
                    "-ss",
                    f"{float(cut['cut_start_s']):.6f}",
                    "-t",
                    f"{float(cut['cut_duration_s']):.6f}",
                    "-c:a",
                    "flac",
                    str(cut_audio),
                ],
                timeout_s=ASSEMBLE_TIMEOUT_S,
                binary=ffmpeg_path(),
            )
            audio_path = cut_audio
        raw_cut = render.timeline.get("video_cut")
        video_cut = VideoCut.model_validate(raw_cut) if raw_cut else None
        try:
            await assemble(segment_paths, audio_path, out, work_dir, fps=fps, video_cut=video_cut)
        except RenderError as error:
            if error.code == "render.av_drift":
                raise PermanentError(error.code, str(error)) from error
            raise
        render_seconds = time.monotonic() - started

        # 3) grava o asset, o render e aplica render_ready
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                out,
                "render",
                source={"role": "render", "render_id": str(render_id)},
                # render de trecho é preview: some sozinho pela limpeza (F3-T21)
                retention="ephemeral" if is_range else "until_published",
                delete_source=True,
                duration_s=duration_s,
                width=width,
                height=height,
            )
            render = await session.get(Render, render_id)
            if render is None:
                raise PermanentError("render.not_found", "render não existe")
            now = utcnow()
            render.output_asset_id = asset.id
            render.duration_s = duration_s
            render.render_seconds = render_seconds
            render.backend = "inline"
            render.status = "done"
            render.updated_at = now
            asset_id = asset.id
            retired_keys: list[str] = []
            if is_range:
                # só o último trecho da produção fica no disco (F3-T21)
                retired_keys = await _retire_previous_range_outputs(
                    session, production_id, render_id
                )

            have_seo = await _has_rows(session, SeoMetadata, production_id)
            have_thumbnail = await _has_rows(session, Thumbnail, production_id)
            row = None
            # prévia de trecho não é o render da produção: não move o estado (F3-T21)
            if not is_range:
                try:
                    row = await production_service.apply_event(
                        session,
                        project_id=project_id,
                        production_id=production_id,
                        event="render_ready",
                        now=now,
                        actor_type="system",
                        have_seo=have_seo,
                        have_thumbnail=have_thumbnail,
                    )
                except DomainError:
                    # Fora de PRODUCING a máquina recusa antes de gravar: o render fica pronto e
                    # a produção segue no estado atual.
                    row = None
            await session.commit()
            for key in retired_keys:
                await storage.delete(key)
            if row is not None and ctx.event_bus is not None:
                production_service.publish_updated(ctx.event_bus, project_id, row)
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
    return {
        "cached": False,
        "render_id": str(render_id),
        "asset_id": str(asset_id),
        "duration_s": duration_s,
        "render_seconds": render_seconds,
    }
