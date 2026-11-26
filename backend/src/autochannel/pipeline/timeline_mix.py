"""Ligação entre o rascunho do editor e o áudio mestre (ADR-019), usada pela API e pelos jobs.

- `base_scenes` da narração atual (cena e quadros, na ordem do roteiro) ficam no mestre;
- o rascunho guarda as `base_scenes` do render de onde nasceu. Se diferem, a narração mudou
  depois da edição: o rascunho está velho e espera o *rebase* do editor;
- `editor_mix` do rascunho comparado com o `edit` aplicado no mestre diz se é preciso remontar.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.job import Job
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_audio import (
    BaseScenes,
    editor_mix,
    mix_digest,
    neutral_mix,
)
from autochannel.domain.timeline_doc import Doc, clone
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability, JobStatus
from autochannel.render.framegrid import build_frame_grid

AUDIO_JOB = "audio.master"
RETRY_WHILE_AUDIO_PENDING = timedelta(seconds=3)


def normalize_base(base: list[Any] | None) -> BaseScenes | None:
    if base is None:
        return None
    return [[str(scene_id), int(frames)] for scene_id, frames in base]


async def current_draft(
    session: AsyncSession, production_id: uuid.UUID, variant: str
) -> TimelineDraft | None:
    draft: TimelineDraft | None = await session.scalar(
        select(TimelineDraft).where(
            TimelineDraft.production_id == production_id,
            TimelineDraft.variant == variant,
            TimelineDraft.is_current.is_(True),
        )
    )
    return draft


async def master_of(
    session: AsyncSession, production_id: uuid.UUID, variant: str
) -> AudioMaster | None:
    master: AudioMaster | None = await session.scalar(
        select(AudioMaster).where(
            AudioMaster.production_id == production_id, AudioMaster.variant == variant
        )
    )
    return master


def master_base_scenes(master: AudioMaster | None, fps: int) -> BaseScenes | None:
    """Cenas da narração atual. Mestres antigos (sem o campo) só servem se não foram editados."""
    if master is None:
        return None
    params = master.mix_params or {}
    if params.get("base_scenes") is not None:
        return normalize_base(params["base_scenes"])
    if params.get("edit") is not None or not master.scene_boundaries:
        return None
    ordered = sorted(master.scene_boundaries, key=lambda b: float(b["start_s"]))
    if all("frame_count" in entry for entry in ordered):
        return [[str(entry["scene_id"]), int(entry["frame_count"])] for entry in ordered]
    times = [float(entry["start_s"]) for entry in ordered] + [float(ordered[-1]["end_s"])]
    try:
        grid = build_frame_grid(times, fps)
    except ValueError:
        return None
    return [
        [str(entry["scene_id"]), count] for entry, (_, count) in zip(ordered, grid, strict=True)
    ]


def applied_mix(master: AudioMaster | None) -> dict[str, Any]:
    """O que o mestre atual já aplica do editor; mestre sem rascunho equivale ao neutro."""
    if master is None:
        return neutral_mix()
    params = master.mix_params or {}
    if params.get("edit") is not None:
        return dict(params["edit"])
    # mestre sem edição: aplica o volume de trilha com que foi mixado (o do projeto)
    if params.get("music_volume") is not None:
        return neutral_mix(float(params["music_volume"]))
    return neutral_mix()


async def draft_base_scenes(session: AsyncSession, doc: Doc) -> BaseScenes | None:
    """Narração de onde o rascunho nasceu: gravada no documento ou lida do render de origem."""
    if doc.get("base_scenes") is not None:
        return normalize_base(doc["base_scenes"])
    source = doc.get("source_render_id")
    if source is None:
        return None
    render = await session.get(Render, uuid.UUID(str(source)))
    if render is None:
        return None
    return [
        [str(scene["scene_id"]), int(scene["frame_count"])] for scene in render.timeline["scenes"]
    ]


async def draft_audio_base(
    session: AsyncSession, doc: Doc, master: AudioMaster | None
) -> BaseScenes | None:
    """Base para o plano de áudio do rascunho, ou `None` se o rascunho está velho (a narração
    mudou depois dele) e precisa do *rebase* antes de mandar no mestre."""
    fps = int(doc["fps"])
    master_base = master_base_scenes(master, fps)
    base = await draft_base_scenes(session, doc)
    if base is None:
        return master_base
    if master_base is not None and base != master_base:
        return None
    return base


def wanted_differs(wanted: dict[str, Any], master: AudioMaster | None) -> bool:
    return mix_digest(wanted) != mix_digest(applied_mix(master))


def _stamp(master: AudioMaster | None) -> str:
    """Muda sempre que o mestre é regravado: a mesma mixagem volta a ser pedida depois de outra
    (A→B→A) sem cair no job concluído da primeira vez."""
    if master is None:
        return "none"
    return master.updated_at.isoformat()


async def enqueue_remix(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    variant: str,
    master: AudioMaster | None,
    wanted: dict[str, Any],
    build: bool,
    priority: int = 100,
) -> Job:
    """Pede o `audio.master`. O job lê o rascunho atual quando roda (não leva a mixagem no
    payload), então um pedido antigo ainda na fila nunca grava um estado já desfeito."""
    mode = "build" if build else "mix"
    return await enqueue(
        session,
        AUDIO_JOB,
        {"production_id": str(production_id), "variant": variant, "build": build},
        now=utcnow(),
        project_id=project_id,
        priority=priority,
        required_capability=Capability.FFMPEG,
        idempotency_key=(
            f"audio.master:{production_id}:{variant}:{mix_digest(wanted)}:{_stamp(master)}:{mode}"
        ),
    )


async def sync_master_with_draft(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    draft: TimelineDraft,
    build: bool = False,
    priority: int = 100,
) -> bool:
    """Enfileira a remontagem do mestre se a mixagem derivada do rascunho mudou (qualquer
    operação, desfazer, refazer, restaurar ou *rebase*). Devolve se enfileirou."""
    master = await master_of(session, production_id, draft.variant)
    base = await draft_audio_base(session, draft.document, master)
    if base is None:
        return False
    wanted = editor_mix(draft.document, base)
    if not wanted_differs(wanted, master):
        return False
    await enqueue_remix(
        session,
        project_id=project_id,
        production_id=production_id,
        variant=draft.variant,
        master=master,
        wanted=wanted,
        build=build,
        priority=priority,
    )
    return True


async def audio_job_pending(session: AsyncSession, production_id: uuid.UUID) -> bool:
    found = await session.scalar(
        select(Job.id)
        .where(
            Job.type == AUDIO_JOB,
            Job.status.in_([JobStatus.QUEUED.value, JobStatus.LEASED.value]),
            Job.payload["production_id"].as_string() == str(production_id),
        )
        .limit(1)
    )
    return found is not None


async def refresh_clip_assets(session: AsyncSession, doc: Doc) -> tuple[Doc, bool]:
    """Clipe trocado na cena depois da edição (troca de clipe, vídeo por IA): o rascunho passa a
    usar o clipe atual da cena, mantendo cortes e posições. Devolve (documento, mudou)."""
    ids = {uuid.UUID(str(clip["scene_id"])) for clip in doc.get("clips", [])}
    if not ids:
        return doc, False
    scenes = {
        str(scene.id): scene
        for scene in (await session.scalars(select(Scene).where(Scene.id.in_(ids)))).all()
    }
    out = clone(doc)
    fps = int(doc["fps"])
    changed = False
    for clip in out["clips"]:
        scene = scenes.get(str(clip["scene_id"]))
        if scene is None or scene.resolved_asset_id is None:
            continue
        if str(scene.resolved_asset_id) == str(clip["asset_id"]):
            continue
        asset = await session.get(Asset, scene.resolved_asset_id)
        if asset is None:
            continue
        source = (
            round(float(asset.duration_s) * fps)
            if asset.kind == "video" and asset.duration_s
            else None
        )
        clip["asset_id"] = str(asset.id)
        clip["source_frames"] = source
        clip["loop"] = (
            source is not None and int(clip["in_frame"]) + int(clip["frame_count"]) > source
        )
        changed = True
    return out, changed


def _aware(moment: datetime) -> datetime:
    # SQLite devolve datas sem fuso; o projeto grava sempre em UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


async def ensure_edited_render_current(
    session: AsyncSession, production_id: uuid.UUID, variant: str = "long_16x9"
) -> None:
    """Agendar e exportar publicam o render mais recente: com edição no editor que ainda não
    virou render, recusa (409) em vez de publicar a versão sem as edições (ADR-019).

    Vale também ao contrário: o render mais recente é de uma edição que depois foi desfeita.
    """
    draft = await current_draft(session, production_id, variant)
    if draft is None:
        return
    render = await session.scalar(
        select(Render)
        .where(
            Render.production_id == production_id,
            Render.variant == variant,
            Render.status == "done",
        )
        .order_by(Render.version.desc())
        .limit(1)
    )
    edited = bool((draft.manual_edits or {}).get("base_log"))
    if not edited and (render is None or render.timeline_draft_id is None):
        return  # nada editado e o render (se houver) é o do roteiro
    if (
        render is not None
        and render.timeline_draft_id == draft.id
        and _aware(render.created_at) >= _aware(draft.updated_at)
    ):
        return
    raise DomainError(
        code="timeline.edited_render_pending",
        title="A versão editada ainda não foi renderizada",
        status=409,
        detail="Abra o editor e use Renderizar versão editada antes de agendar ou exportar.",
    )
