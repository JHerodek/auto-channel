"""Storyboard: pôster por cena (frame do meio do clipe) e o evento `storyboard_ready`.

`storyboard.build` é enfileirado pelo `assets.resolve` e pelo `voice.align`. Cada disparo só age
quando as duas partes estão prontas. Se a produção já saiu de PRODUCING (o outro job falhou e ela
foi a FAILED, foi arquivada, ou o disparo irmão já avançou), o job conclui sem aplicar o evento e
registra no log; qualquer outro erro da máquina de estados propaga e falha o job.
"""

import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.voiceover import Voiceover
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline import productions as production_service
from autochannel.render.ffmpeg.run import run_checked
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

log = structlog.get_logger()

# Estados em que o `storyboard_ready` perdeu o sentido: o outro job paralelo falhou ou o usuário
# arquivou. Nada a avançar, e isso não é erro deste job.
_DEAD_STATUSES = frozenset({"FAILED", "ARCHIVED"})

POSTER_WIDTH = 640
POSTER_TIMEOUT_S = 60


async def extract_poster(clip: Path, out: Path, *, at_s: float) -> None:
    """Um frame JPEG do clipe no instante `at_s`, redimensionado para 640 px de largura."""
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{at_s:.3f}",
            "-i",
            str(clip),
            "-frames:v",
            "1",
            "-vf",
            f"scale={POSTER_WIDTH}:-2",
            "-q:v",
            "4",
            str(out),
        ],
        timeout_s=POSTER_TIMEOUT_S,
    )


async def storyboard_gate(session: AsyncSession, project_id: uuid.UUID) -> bool:
    """Portão opcional: ligado, a produção para em STORYBOARD_REVIEW antes do áudio mestre."""
    values = (await SettingsService(session).resolve_for("voice", project_id)).values
    return bool(values.get("storyboard_gate", False))


@job_handler("storyboard.build")
async def build_storyboard(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura: só segue se todas as cenas têm clipe e a narração já tem tempos
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        if production.status in _DEAD_STATUSES:
            _log_skip(ctx, production, "production_not_active")
            return {"ready": False, "posters": 0, "skipped": production.status}
        if production.current_script_id is None:
            return {"ready": False, "posters": 0}
        scenes = (
            (
                await session.execute(
                    select(Scene)
                    .where(Scene.script_id == production.current_script_id)
                    .order_by(Scene.position)
                )
            )
            .scalars()
            .all()
        )
        voiceover = await session.scalar(
            select(Voiceover).where(
                Voiceover.production_id == production_id,
                Voiceover.script_id == production.current_script_id,
            )
        )
        if not scenes or voiceover is None or not voiceover.word_timings:
            return {"ready": False, "posters": 0}
        if any(scene.resolved_asset_id is None for scene in scenes):
            return {"ready": False, "posters": 0}
        clips: list[tuple[uuid.UUID, str, float, bool]] = []
        for scene in scenes:
            clip = await session.get(Asset, scene.resolved_asset_id)
            if clip is None:
                return {"ready": False, "posters": 0}
            clips.append(
                (
                    scene.id,
                    clip.storage_key,
                    float(clip.duration_s or 0.0),
                    scene.poster_asset_id is not None,
                )
            )
        gate = await storyboard_gate(session, project.id)
        project_id_value = project.id

    # 2) pôster por cena que ainda não tem um (idempotente)
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="storyboard-", dir=ctx.storage_root))
    made = 0
    try:
        for scene_id, storage_key, duration_s, has_poster in clips:
            if has_poster:
                continue
            out = work_dir / f"poster-{uuid.uuid4().hex}.jpg"
            await extract_poster(storage.local_path(storage_key), out, at_s=duration_s / 2)
            async with ctx.session_factory() as session:
                poster = await ingest(
                    session,
                    storage,
                    project_id_value,
                    out,
                    "image",
                    source={"role": "poster"},
                    retention="ephemeral",
                    delete_source=True,
                )
                scene_row = await session.get(Scene, scene_id)
                if scene_row is not None:
                    scene_row.poster_asset_id = poster.id
                    scene_row.updated_at = utcnow()
                await session.commit()
            made += 1
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    # 3) aplica storyboard_ready. FAILED/ARCHIVED (job irmão falhou) e estados já adiante (disparo
    # irmão já aplicou) concluem sem aplicar; erros reais da máquina de estados propagam.
    async with ctx.session_factory() as session:
        current = await session.get(Production, production_id)
        if current is None:
            raise PermanentError("production.not_found", "produção não existe")
        if current.status != "PRODUCING":
            _log_skip(
                ctx,
                current,
                "production_not_active" if current.status in _DEAD_STATUSES else "already_advanced",
            )
            return {"ready": True, "posters": made, "applied": False, "gate": gate}
        row = await production_service.apply_event(
            session,
            project_id=project_id_value,
            production_id=production_id,
            event="storyboard_ready",
            now=utcnow(),
            actor_type="system",
            storyboard_gate=gate,
        )
        await session.commit()
    if ctx.event_bus is not None:
        production_service.publish_updated(ctx.event_bus, project_id_value, row)
    return {"ready": True, "posters": made, "applied": True, "gate": gate}


def _log_skip(ctx: JobContext, production: Production, reason: str) -> None:
    log.warning(
        "storyboard_ready_skipped",
        reason=reason,
        status=production.status,
        project_id=str(production.project_id),
        production_id=str(production.id),
        job_id=str(ctx.job_id),
    )
