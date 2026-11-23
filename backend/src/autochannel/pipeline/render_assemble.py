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
from autochannel.render.assemble import assemble
from autochannel.render.errors import RenderError
from autochannel.render.junctions import build_montage
from autochannel.render.timeline import Timeline
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage


async def _has_rows(session: AsyncSession, model: Any, production_id: uuid.UUID) -> bool:
    count = await session.scalar(
        select(func.count()).select_from(model).where(model.production_id == production_id)
    )
    return bool(count)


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
        duration_s = int(render.timeline["total_frames"]) / fps
        project_id, production_id = render.project_id, render.production_id

    # 2) montagem fora da sessão; o FFmpeg não pode segurar a transação
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="assemble-", dir=ctx.storage_root))
    started = time.monotonic()
    try:
        out = work_dir / f"render-{uuid.uuid4().hex}.mp4"
        try:
            await assemble(segment_paths, audio_path, out, work_dir, fps=fps)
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
                retention="until_published",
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

            have_seo = await _has_rows(session, SeoMetadata, production_id)
            have_thumbnail = await _has_rows(session, Thumbnail, production_id)
            row = None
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
