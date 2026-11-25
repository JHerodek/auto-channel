"""Editor de timeline (F3-T11a/T11b): rascunho, operações validadas, desfazer e versões.

O servidor é a verdade. Cada operação exige `base_version` igual à versão atual; senão 409
`timeline.stale` (edição concorrente). O desfazer usa as pilhas guardadas em `manual_edits`.
"""

import uuid
from copy import deepcopy
from datetime import datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_audio import DEFAULT_MUSIC_VOLUME, check_audio_plan
from autochannel.domain.timeline_doc import Doc, validate_doc
from autochannel.domain.timeline_drafts import paused_since_last_op, reached_op_limit
from autochannel.domain.timeline_history import (
    History,
    apply_and_record,
    can_redo,
    can_undo,
    empty_history,
    record,
    redo,
    undo,
)
from autochannel.domain.timeline_ops import CLIENT_OPS, apply_op, inverse_of
from autochannel.domain.timeline_rebase import match_scenes, rebase
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.timeline_mix import (
    draft_audio_base,
    master_of,
    refresh_clip_assets,
    sync_master_with_draft,
)
from autochannel.render.proxies import SPRITE_RECIPE, WAVE_RECIPE, derived_hash, proxy_hash
from autochannel.render.range import slice_timeline
from autochannel.settings.schemas import VideoSettings
from autochannel.settings.service import SettingsService

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}/timeline", tags=["timeline"]
)


# Formato editável: o vídeo longo ou o Short (cada um com rascunho e áudio mestre próprios).
Variant = Literal["long_16x9", "short_9x16"]
VariantQuery = Annotated[Variant, Query()]


class OpIn(BaseModel):
    base_version: int
    op: dict[str, Any]


class BaseIn(BaseModel):
    base_version: int


class DraftOut(BaseModel):
    version: int
    variant: str
    document: dict[str, Any]
    can_undo: bool
    can_redo: bool


class VersionOut(BaseModel):
    version: int
    is_current: bool
    created_at: datetime


def _doc_from_render(
    render: Render, durations: dict[uuid.UUID, float], music_volume: float = DEFAULT_MUSIC_VOLUME
) -> Doc:
    """Converte a timeline congelada do render no documento editável (quadros inteiros)."""
    timeline = render.timeline
    fps = int(timeline["profile"]["fps"])
    clips = []
    for scene in timeline["scenes"]:
        asset_id = uuid.UUID(str(scene["clip"]["asset_id"]))
        source_s = durations.get(asset_id)
        in_frame = round(float(scene["clip"]["in_s"]) * fps)
        frame_count = int(scene["frame_count"])
        # Fonte real (quadros) e marca de loop: o render repete um vídeo mais curto que a cena
        # (`SceneSpec.loop`), então o rascunho aceita passar do fim só nesse caso (F3-T21).
        source_frames = round(source_s * fps) if source_s else None
        loop = source_frames is not None and in_frame + frame_count > source_frames
        clips.append(
            {
                "id": f"c{scene['index'] + 1}",
                "scene_id": str(scene["scene_id"]),
                "asset_id": str(asset_id),
                "start_frame": int(scene["start_frame"]),
                "in_frame": in_frame,
                "frame_count": frame_count,
                "volume": 1.0,
                "source_frames": source_frames,
                "loop": loop,
                # quadros totais da cena: base do zoom do Ken Burns quando um trecho é aparado
                "scene_frames": frame_count,
                # posição do clipe dentro da cena: legendas e narração seguem daqui (ADR-019)
                "scene_offset": 0,
            }
        )
    audio = timeline.get("audio", {})
    return {
        "version": 2,
        "variant": render.variant,
        "fps": fps,
        "clips": clips,
        "texts": [],
        "transitions": [],
        "audio": {"master_asset_id": str(audio.get("asset_id", "")), "music_volume": music_volume},
        # narração de onde o rascunho nasceu (cena e quadros, na ordem): se o áudio mestre passar
        # a ter outra, o rascunho está velho e espera o rebase (ADR-019)
        "base_scenes": [[str(s["scene_id"]), int(s["frame_count"])] for s in timeline["scenes"]],
    }


async def _current(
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


async def _music_volume(session: AsyncSession, render: Render) -> float:
    """Volume da trilha que o documento recém-aberto mostra: o que o áudio mestre da variante já
    aplica (`mix_params`) ou, sem mestre, o do projeto (`video.music_volume`). Assim abrir o editor
    e editar não muda a trilha sem o usuário pedir."""
    master = await master_of(session, render.production_id, render.variant)
    applied = (master.mix_params or {}).get("music_volume") if master is not None else None
    if applied is not None:
        return float(applied)
    values = (await SettingsService(session).resolve_for("video", render.project_id)).values
    return VideoSettings.model_validate(values).music_volume


async def _render_document(session: AsyncSession, render: Render) -> Doc:
    """Documento editável do render (com a marca da origem), validado."""
    asset_ids = [uuid.UUID(str(s["clip"]["asset_id"])) for s in render.timeline["scenes"]]
    rows = (await session.execute(select(Asset).where(Asset.id.in_(asset_ids)))).scalars().all()
    missing = [str(asset.id) for asset in rows if asset.kind == "video" and not asset.duration_s]
    if missing:
        raise DomainError(
            code="timeline.clip_duration_unknown",
            title="Clipe sem duração",
            status=422,
            detail="Um clipe de vídeo não tem duração medida; refaça o render.",
        )
    durations = {asset.id: float(asset.duration_s or 0) for asset in rows}
    document = _doc_from_render(render, durations, await _music_volume(session, render))
    document["source_render_id"] = str(render.id)
    validate_doc(document)
    return document


async def _script_render(
    session: AsyncSession, production_id: uuid.UUID, variant: str
) -> Render | None:
    """Render mais recente do roteiro (base do rascunho). Renders feitos do próprio rascunho
    (`timeline_draft_id`) não são base nova."""
    render: Render | None = await session.scalar(
        select(Render)
        .where(
            Render.production_id == production_id,
            Render.variant == variant,
            Render.timeline_draft_id.is_(None),
        )
        .order_by(Render.version.desc())
        .limit(1)
    )
    return render


def _needs_rebase(draft: TimelineDraft, render: Render | None) -> bool:
    source = draft.document.get("source_render_id")
    return render is not None and source not in (None, str(render.id))


def _no_render() -> DomainError:
    return DomainError(
        code="timeline.no_render",
        title="Ainda não há timeline para editar",
        status=409,
        detail="Gere o render uma vez para abrir o editor.",
    )


def _check_base(expected: int, base_version: int) -> None:
    if base_version != expected:
        raise DomainError(
            code="timeline.stale",
            title="A timeline mudou",
            status=409,
            detail=f"Versão atual {expected}; a sua era {base_version}. Recarregue.",
        )


async def _preview(session: AsyncSession, production_id: uuid.UUID, variant: str) -> DraftOut:
    """O que o editor mostra, sem gravar nada (o `GET` não tem efeito colateral).

    Sem rascunho, é o documento do render com a versão 1. Com render novo do roteiro, é o
    *rebase* calculado em memória com a versão que ele vai ter (`versão + 1`, pilhas vazias):
    a primeira escrita (`POST`) com essa `base_version` grava o rebase e aplica a edição. O
    cálculo é determinístico, então o documento gravado é o mesmo que o editor viu.
    """
    render = await _script_render(session, production_id, variant)
    draft = await _current(session, production_id, variant)
    if draft is None:
        if render is None:
            raise _no_render()
        document = await _render_document(session, render)
        return DraftOut(
            version=1, variant=variant, document=document, can_undo=False, can_redo=False
        )
    if render is not None and _needs_rebase(draft, render):
        document, _ = await _rebased_document(session, draft, render)
        version, history = draft.version + 1, empty_history()
    else:
        document, version, history = draft.document, draft.version, _history(draft)
    refreshed, _ = await refresh_clip_assets(session, document)
    return DraftOut(
        version=version,
        variant=draft.variant,
        document=refreshed,
        can_undo=can_undo(history),
        can_redo=can_redo(history),
    )


async def _ensure_draft(
    session: AsyncSession,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    variant: str,
    base_version: int | None = None,
) -> TimelineDraft:
    """Rascunho atual, gravado (só nas escritas). Se há render novo do roteiro, as edições são
    reaplicadas nele (rebase, F3-T20) e gravadas como a versão seguinte.

    `base_version` é a versão que o editor viu no `GET` (`_preview`): a atual ou, com rebase
    pendente, a que o rebase vai ter. Outra versão é 409 `timeline.stale`, antes de gravar.
    """
    render = await _script_render(session, production_id, variant)
    draft = await _current(session, production_id, variant)
    if base_version is not None:
        if draft is None:
            expected = 1
        else:
            expected = draft.version + (1 if _needs_rebase(draft, render) else 0)
        _check_base(expected, base_version)
    if draft is not None:
        if render is not None and _needs_rebase(draft, render):
            draft = await _rebase_draft(session, draft, render)
            await sync_master_with_draft(
                session, project_id=project_id, production_id=production_id, draft=draft
            )
        refreshed, changed = await refresh_clip_assets(session, draft.document)
        if changed:
            # clipe trocado na cena (troca de clipe, vídeo por IA): o editor mostra o atual
            draft.document = refreshed
            draft.updated_at = utcnow()
        return draft
    if render is None:
        raise _no_render()
    document = await _render_document(session, render)
    now = utcnow()
    draft = TimelineDraft(
        project_id=project_id,
        production_id=production_id,
        variant=variant,
        version=1,
        is_current=True,
        document=document,
        manual_edits={**empty_history(), "base_log": []},
        created_at=now,
        updated_at=now,
    )
    session.add(draft)
    await session.flush()
    return draft


async def _scene_infos(session: AsyncSession, doc: Doc) -> list[dict[str, Any]]:
    ids = {uuid.UUID(str(clip["scene_id"])) for clip in doc["clips"]}
    rows = (await session.scalars(select(Scene).where(Scene.id.in_(ids)))).all() if ids else []
    return [
        {
            "id": str(scene.id),
            "position": scene.position,
            "narration_text": scene.narration_text,
            "content_hash": scene.content_hash,
            "locked": scene.locked,
        }
        for scene in rows
    ]


async def _rebased_document(
    session: AsyncSession, draft: TimelineDraft, render: Render
) -> tuple[Doc, list[dict[str, Any]]]:
    """Render novo: cenas casadas, edições reaplicadas e conflitos no documento (sem gravar)."""
    new_doc = await _render_document(session, render)
    old_scenes = await _scene_infos(session, draft.document)
    mapping = match_scenes(old_scenes, await _scene_infos(session, new_doc))
    locked = frozenset(str(scene["id"]) for scene in old_scenes if scene["locked"])
    rebased, conflicts, applied = rebase(
        draft.document, _base_log(draft), new_doc, mapping, locked_scenes=locked
    )
    rebased["conflicts"] = conflicts
    return rebased, applied


async def _rebase_draft(
    session: AsyncSession, draft: TimelineDraft, render: Render
) -> TimelineDraft:
    """Grava o rebase como a versão seguinte (a que o `GET` já mostrou)."""
    rebased, applied = await _rebased_document(session, draft, render)
    successor = await _open_next_version(session, draft, utcnow())
    successor.document = rebased
    successor.manual_edits = {**empty_history(), "base_log": applied}
    successor.ops_since_version = 0
    await session.flush()
    return successor


def _history(draft: TimelineDraft) -> History:
    if not draft.manual_edits:
        return empty_history()
    return cast(
        History,
        {"undo": draft.manual_edits.get("undo", []), "redo": draft.manual_edits.get("redo", [])},
    )


def _base_log(draft: TimelineDraft) -> list[dict[str, Any]]:
    """Operações aplicadas sobre a base atual (o render), em ordem. O rebase as reaplica."""
    if not draft.manual_edits:
        return []
    return list(draft.manual_edits.get("base_log", []))


def _store(draft: TimelineDraft, history: History, base_log: list[dict[str, Any]]) -> None:
    draft.manual_edits = {"undo": history["undo"], "redo": history["redo"], "base_log": base_log}


def _out(draft: TimelineDraft) -> DraftOut:
    history = _history(draft)
    return DraftOut(
        version=draft.version,
        variant=draft.variant,
        document=draft.document,
        can_undo=can_undo(history),
        can_redo=can_redo(history),
    )


async def _commit(session: AsyncSession) -> None:
    """Grava; se outra requisição alterou o rascunho no meio (bloqueio otimista) ou criou a mesma
    versão, vira 409 `timeline.stale` em vez de perder a edição ou devolver 500."""
    try:
        await session.commit()
    except (StaleDataError, IntegrityError) as error:
        await session.rollback()
        raise DomainError(
            code="timeline.stale",
            title="A timeline mudou",
            status=409,
            detail="Outra alteração chegou primeiro. Recarregue.",
        ) from error


@router.get("", response_model=DraftOut)
async def get_timeline(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    """Documento do editor. Só lê: o rebase pendente e o rascunho novo são gravados na primeira
    escrita (`POST`), nunca aqui."""
    await get_production_or_404(session, context.project_id, production_id)
    return await _preview(session, production_id, variant)


def _client_op(raw: dict[str, Any]) -> dict[str, Any]:
    """Operação vinda do cliente: só nomes públicos (`restore` é interno do desfazer) e sem
    chaves reservadas (`_scene` é carimbada pelo servidor)."""
    name = raw.get("op")
    if name not in CLIENT_OPS:
        raise DomainError(
            code="timeline.unknown_op",
            title="Operação desconhecida",
            status=422,
            errors=[{"field": "op", "message": f"operação não permitida: {name}"}],
        )
    return {key: value for key, value in raw.items() if not str(key).startswith("_")}


async def _check_audio(session: AsyncSession, draft: TimelineDraft, document: Doc) -> None:
    """Recusa (422) já no pedido a edição que o áudio mestre não consegue acompanhar, em vez de
    deixar o render falhar depois. Rascunho velho (narração mudou) espera o rebase."""
    master = await master_of(session, draft.production_id, draft.variant)
    base = await draft_audio_base(session, document, master)
    if base is not None:
        check_audio_plan(document, base)


async def _sync_audio(session: AsyncSession, project_id: uuid.UUID, draft: TimelineDraft) -> None:
    """Toda mudança do documento passa por aqui: se a mixagem derivada dele mudou (cortes,
    ordem, volumes, ajustes de áudio), o áudio mestre é remontado (ADR-019, F3-T19)."""
    await sync_master_with_draft(
        session, project_id=project_id, production_id=draft.production_id, draft=draft
    )


@router.post("/ops", response_model=DraftOut)
async def apply_timeline_op(
    production_id: uuid.UUID,
    body: OpIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    # a cena do clipe vai carimbada na operação: se o clipe for apagado depois, o rebase acha a cena
    op = _client_op(body.op)
    scene_of = {str(clip["id"]): str(clip["scene_id"]) for clip in draft.document["clips"]}
    if "clip" in op and str(op["clip"]) in scene_of:
        op["_scene"] = scene_of[str(op["clip"])]
    document, history = apply_and_record(draft.document, _history(draft), op)
    await _check_audio(session, draft, document)
    draft = await _record_edit(session, draft, document, history, op)
    await _sync_audio(session, context.project_id, draft)
    await _commit(session)
    return _out(draft)


async def _record_edit(
    session: AsyncSession,
    draft: TimelineDraft,
    document: Doc,
    history: History,
    op: dict[str, Any],
) -> TimelineDraft:
    """Grava uma edição: documento, pilhas, registro do rebase (`base_log`) e autosave. Toda
    edição passa por aqui, então a pilha de desfazer e o `base_log` andam sempre juntos.

    Autosave: uma pausa desde a última operação (`updated_at`) congela a versão como estava antes
    desta operação; o limite de operações congela depois dela."""
    now = utcnow()
    if paused_since_last_op(draft.ops_since_version, draft.updated_at, now):
        draft = await _open_next_version(session, draft, now)
    draft.document = document
    _store(draft, history, [*_base_log(draft), op])
    draft.ops_since_version += 1
    draft.updated_at = now
    if reached_op_limit(draft.ops_since_version):
        draft = await _open_next_version(session, draft, now)
    return draft


async def _open_next_version(
    session: AsyncSession, current: TimelineDraft, now: datetime
) -> TimelineDraft:
    """Congela a versão atual (fica como snapshot) e abre a próxima com o mesmo conteúdo."""
    current.is_current = False
    successor = TimelineDraft(
        project_id=current.project_id,
        production_id=current.production_id,
        variant=current.variant,
        version=current.version + 1,
        is_current=True,
        document=deepcopy(current.document),
        manual_edits=deepcopy(current.manual_edits),
        based_on_script_id=current.based_on_script_id,
        based_on_voiceover_id=current.based_on_voiceover_id,
        ops_since_version=0,
        created_at=now,
        updated_at=now,
    )
    session.add(successor)
    await session.flush()
    return successor


@router.get("/versions", response_model=list[VersionOut])
async def list_versions(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> list[VersionOut]:
    await get_production_or_404(session, context.project_id, production_id)
    rows = (
        await session.scalars(
            select(TimelineDraft)
            .where(
                TimelineDraft.production_id == production_id,
                TimelineDraft.variant == variant,
            )
            .order_by(TimelineDraft.version.desc())
        )
    ).all()
    return [
        VersionOut(version=row.version, is_current=row.is_current, created_at=row.created_at)
        for row in rows
    ]


@router.post("/versions/{version}/actions/restore", response_model=DraftOut)
async def restore_version(
    production_id: uuid.UUID,
    version: int,
    body: BaseIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    """Restaurar cria uma versão nova com o conteúdo da antiga; o histórico nunca é reescrito.

    Exige `base_version` (restaurar por cima de uma edição que o cliente não viu seria perdê-la)
    e leva o registro de operações (`base_log`) da versão de origem: é ele que o rebase reaplica
    num render novo. Se a versão é de um render anterior, o rebase acontece já aqui.
    """
    await get_production_or_404(session, context.project_id, production_id)
    current = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    source = await session.scalar(
        select(TimelineDraft).where(
            TimelineDraft.production_id == production_id,
            TimelineDraft.variant == variant,
            TimelineDraft.version == version,
        )
    )
    if source is None:
        raise DomainError(
            code="timeline.version_not_found",
            title="Versão não encontrada",
            status=404,
            detail=f"Não existe a versão {version} da timeline.",
        )
    now = utcnow()
    current.is_current = False
    restored = TimelineDraft(
        project_id=current.project_id,
        production_id=current.production_id,
        variant=current.variant,
        version=current.version + 1,
        is_current=True,
        document=deepcopy(source.document),
        manual_edits={**empty_history(), "base_log": deepcopy(_base_log(source))},
        based_on_script_id=current.based_on_script_id,
        based_on_voiceover_id=current.based_on_voiceover_id,
        ops_since_version=0,
        created_at=now,
        updated_at=now,
    )
    session.add(restored)
    await session.flush()
    restored = await _ensure_draft(session, context.project_id, production_id, variant)
    await _sync_audio(session, context.project_id, restored)
    await _commit(session)
    return _out(restored)


@router.post("/actions/undo", response_model=DraftOut)
async def undo_timeline(
    production_id: uuid.UUID,
    body: BaseIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    document, history = undo(draft.document, _history(draft))
    draft.document = document
    base = _base_log(draft)
    _store(draft, history, base[:-1])
    draft.updated_at = utcnow()
    await _sync_audio(session, context.project_id, draft)
    await _commit(session)
    return _out(draft)


@router.post("/actions/redo", response_model=DraftOut)
async def redo_timeline(
    production_id: uuid.UUID,
    body: BaseIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    document, history = redo(draft.document, _history(draft))
    redone = history["undo"][-1]["op"]
    if "_conflict" in redone:  # conflito aplicado (F3-T20): sai da lista de novo
        document = {
            **document,
            "conflicts": [c for c in document.get("conflicts", []) if c != redone["_conflict"]],
        }
    draft.document = document
    _store(draft, history, [*_base_log(draft), redone])
    draft.updated_at = utcnow()
    await _sync_audio(session, context.project_id, draft)
    await _commit(session)
    return _out(draft)


@router.post("/actions/render", status_code=202)
async def render_edited_version(
    production_id: uuid.UUID,
    body: BaseIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> JSONResponse:
    """Renderizar versão editada (ADR-019): o render final sai do rascunho atual.

    Se o áudio mestre ainda não segue o documento, o `timeline.build` pede a remontagem e monta
    quando ela terminar. O MP4 vira o render mais recente, que a aprovação e a publicação usam.
    """
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    job = await enqueue(
        session,
        "timeline.build",
        {"production_id": str(production_id), "variant": variant},
        now=utcnow(),
        project_id=context.project_id,
        required_capability=Capability.FFMPEG,
        idempotency_key=f"timeline.build:edited:{draft.id}:{draft.version}.{draft.revision}",
    )
    await _commit(session)
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


# --------------------------------------------------------------------------------------------
# Mídia da prévia: proxies 360p, sprites de miniaturas e forma de onda (F3-T14)
# --------------------------------------------------------------------------------------------

PROXY_JOB = "proxy.build"
PROXY_PRIORITY = 200  # baixa prioridade: não compete com o render (fila pega menor número antes)


class ClipMediaOut(BaseModel):
    asset_id: uuid.UUID
    proxy_asset_id: uuid.UUID | None
    sprite_asset_id: uuid.UUID | None
    sprite: dict[str, Any] | None  # manifesto: interval_s, w, h, count


class TimelineMediaOut(BaseModel):
    clips: list[ClipMediaOut]
    waveform_asset_id: uuid.UUID | None
    # True enquanto algum derivado ainda não existe (o job foi enfileirado ou está rodando).
    pending: bool


async def _current_clip_ids(
    session: AsyncSession, project_id: uuid.UUID, script_id: uuid.UUID | None
) -> list[uuid.UUID]:
    """Clipes de vídeo do roteiro atual, na ordem das cenas, sem repetir."""
    if script_id is None:
        return []
    rows = await session.scalars(
        select(Scene.resolved_asset_id)
        .join(Asset, Asset.id == Scene.resolved_asset_id)
        .where(
            Scene.project_id == project_id,
            Scene.script_id == script_id,
            Asset.kind == "video",
        )
        .order_by(Scene.position)
    )
    ordered: list[uuid.UUID] = []
    for asset_id in rows:
        if asset_id is not None and asset_id not in ordered:
            ordered.append(asset_id)
    return ordered


async def _enqueue_derived(
    session: AsyncSession,
    payload: dict[str, Any],
    *,
    project_id: uuid.UUID,
    now: datetime,
    idempotency_key: str,
) -> None:
    """Pede o `proxy.build` uma vez por derivado. Se o job da chave já terminou e o derivado não
    existe (a limpeza apagou o arquivo efêmero), a chave é liberada e o job volta à fila; senão
    a prévia ficaria `pending` para sempre."""
    done = await session.scalar(
        select(Job).where(
            Job.idempotency_key == idempotency_key, Job.status == JobStatus.SUCCEEDED.value
        )
    )
    if done is not None:
        done.idempotency_key = None
        await session.flush()
    await enqueue(
        session,
        PROXY_JOB,
        payload,
        now=now,
        project_id=project_id,
        priority=PROXY_PRIORITY,
        required_capability=Capability.FFMPEG,
        idempotency_key=idempotency_key,
    )


@router.get("/media", response_model=TimelineMediaOut)
async def get_timeline_media(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> TimelineMediaOut:
    """Mídia da prévia do editor. Enfileira (uma vez por derivado) o que ainda não existe."""
    production = await get_production_or_404(session, context.project_id, production_id)
    project_id = context.project_id
    now = utcnow()
    pending = False

    video_values = (await SettingsService(session).resolve_for("video", project_id)).values
    fps = VideoSettings.model_validate(video_values).fps
    clips: list[ClipMediaOut] = []
    for asset_id in await _current_clip_ids(session, project_id, production.current_script_id):
        source_sha = await session.scalar(select(Asset.sha256).where(Asset.id == asset_id))
        # derivados pela receita atual (hash): um proxy de receita antiga é refeito
        proxy_id = await session.scalar(
            select(Asset.id).where(
                Asset.project_id == project_id,
                Asset.kind == "video",
                Asset.source["proxy_hash"].as_string() == proxy_hash(str(source_sha), fps),
            )
        )
        sprite = await session.scalar(
            select(Asset).where(
                Asset.project_id == project_id,
                Asset.kind == "thumbnail",
                Asset.source["sprite_hash"].as_string()
                == derived_hash(str(source_sha), SPRITE_RECIPE),
            )
        )
        if proxy_id is None or sprite is None:
            pending = True
            await _enqueue_derived(
                session,
                {"production_id": str(production_id), "asset_id": str(asset_id)},
                project_id=project_id,
                now=now,
                idempotency_key=f"proxy.build:{asset_id}:{fps}",
            )
        clips.append(
            ClipMediaOut(
                asset_id=asset_id,
                proxy_asset_id=proxy_id,
                sprite_asset_id=sprite.id if sprite is not None else None,
                sprite=(sprite.source or {}).get("manifest") if sprite is not None else None,
            )
        )

    waveform_id: uuid.UUID | None = None
    # o áudio mestre da variante aberta no editor (o Short tem o seu)
    master = await master_of(session, production_id, variant)
    if master is not None and master.asset_id is not None:
        master_sha = await session.scalar(select(Asset.sha256).where(Asset.id == master.asset_id))
        waveform_id = await session.scalar(
            select(Asset.id).where(
                Asset.project_id == project_id,
                Asset.kind == "waveform",
                Asset.source["waveform_hash"].as_string()
                == derived_hash(str(master_sha), WAVE_RECIPE),
            )
        )
        if waveform_id is None:
            pending = True
            await _enqueue_derived(
                session,
                {"production_id": str(production_id), "audio_asset_id": str(master.asset_id)},
                project_id=project_id,
                now=now,
                idempotency_key=f"proxy.waveform:{master.asset_id}",
            )
    await _commit(session)
    return TimelineMediaOut(clips=clips, waveform_asset_id=waveform_id, pending=pending)


class RangeIn(BaseModel):
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)


@router.post("/actions/render-range", status_code=202)
async def render_range(
    production_id: uuid.UUID,
    body: RangeIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> JSONResponse:
    """ "Renderizar trecho" (F3-T21): render fiel do intervalo, pelo mesmo caminho do final.

    O intervalo é validado aqui (até 10 s, dentro da timeline) antes de enfileirar.
    """
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(session, context.project_id, production_id, variant)
    slice_timeline(draft.document, body.start_frame, body.end_frame)  # valida; erro vira 422
    # o trecho usa o áudio mestre do rascunho: se ele ainda não acompanha a edição, a remontagem
    # entra com a mesma prioridade e o trecho espera por ela (ADR-019)
    await sync_master_with_draft(
        session,
        project_id=context.project_id,
        production_id=production_id,
        draft=draft,
        priority=10,
    )
    job = await enqueue(
        session,
        "timeline.build",
        {
            "production_id": str(production_id),
            "variant": variant,
            "draft_id": str(draft.id),
            # versão do rascunho no pedido: se o editor mudou o documento antes do job rodar,
            # o trecho é recusado como desatualizado (F3-T21)
            "draft_version": draft.version,
            "range": {"start_frame": body.start_frame, "end_frame": body.end_frame},
        },
        now=utcnow(),
        project_id=context.project_id,
        priority=10,  # alta: o usuário está esperando a prévia
        required_capability=Capability.FFMPEG,
        idempotency_key=(
            f"render-range:{draft.id}:{draft.version}.{draft.revision}:{body.start_frame}:{body.end_frame}"
        ),
    )
    await _commit(session)
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


class RangeRenderOut(BaseModel):
    status: str | None  # None: nenhum trecho pedido ainda
    asset_id: uuid.UUID | None
    start_frame: int | None = None
    end_frame: int | None = None


@router.get("/range-render", response_model=RangeRenderOut)
async def get_range_render(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> RangeRenderOut:
    """Último "renderizar trecho" da produção: status e, quando pronto, o vídeo (F3-T21)."""
    await get_production_or_404(session, context.project_id, production_id)
    render = await session.scalar(
        select(Render)
        .where(
            Render.production_id == production_id,
            Render.variant == "range",
            Render.timeline["variant"].as_string() == variant,
        )
        .order_by(Render.created_at.desc())
        .limit(1)
    )
    if render is None:
        return RangeRenderOut(status=None, asset_id=None)
    audio = render.timeline.get("audio", {})
    fps = int(render.timeline["profile"]["fps"])
    start = round(float(audio.get("cut_start_s", 0.0)) * fps)
    # o trecho pedido, não o alargado por transição (o vídeo é cortado de volta na montagem)
    cut = render.timeline.get("video_cut")
    frames = int(cut["frames"]) if cut else int(render.timeline["total_frames"])
    asset_id = render.output_asset_id
    status = render.status
    if status == "done" and (asset_id is None or await session.get(Asset, asset_id) is None):
        # o MP4 foi removido (limpeza ou novo trecho): não devolve um arquivo que não existe
        status, asset_id = "expired", None
    return RangeRenderOut(
        status=status,
        asset_id=asset_id,
        start_frame=start,
        end_frame=start + frames,
    )


@router.post("/actions/dismiss-conflicts", response_model=DraftOut)
async def dismiss_conflicts(
    production_id: uuid.UUID,
    body: BaseIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    """Descarta a lista de conflitos do último rebase (o usuário já viu)."""
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    draft.document = {**draft.document, "conflicts": []}
    draft.updated_at = utcnow()
    await _commit(session)
    return _out(draft)


class ConflictIn(BaseIn):
    index: int = Field(ge=0)


@router.post("/actions/apply-conflict", response_model=DraftOut)
async def apply_conflict(
    production_id: uuid.UUID,
    body: ConflictIn,
    session: SessionDep,
    context: ProjectContextDep,
    variant: VariantQuery = "long_16x9",
) -> DraftOut:
    """Aplicar mesmo assim (F3-T20): só para aparo; refaz o aparo até o limite do clipe."""
    await get_production_or_404(session, context.project_id, production_id)
    draft = await _ensure_draft(
        session, context.project_id, production_id, variant, body.base_version
    )
    conflicts = list(draft.document.get("conflicts", []))
    if body.index >= len(conflicts):
        raise DomainError(code="conflict.not_found", title="Conflito não encontrado", status=404)
    conflict = conflicts[body.index]
    if conflict.get("code") != "trim_clamped":
        raise DomainError(
            code="conflict.no_action",
            title="Este conflito não tem ação de aplicar",
            status=409,
            detail="Só aparo que não coube pode ser aplicado até o limite. Os outros, descarte.",
        )
    delta = int(conflict["delta"])
    applied_doc: Doc | None = None
    applied_delta = 0
    # do aparo pedido em direção a zero: o maior que cabe
    candidates = range(delta, 0, -1) if delta > 0 else range(delta, 0)
    for candidate in candidates:
        try:
            applied_doc, _ = apply_op(
                draft.document,
                {
                    "op": "trim",
                    "clip": conflict["clip"],
                    "edge": conflict["edge"],
                    "delta": candidate,
                },
            )
        except DomainError:
            continue
        applied_delta = candidate
        break
    if applied_doc is None:
        raise DomainError(
            code="conflict.nothing_fits",
            title="Nada cabe no clipe",
            status=409,
            detail="O clipe novo não comporta nenhum aparo desta edição.",
        )
    clip = next(c for c in applied_doc["clips"] if c["id"] == conflict["clip"])
    op = {
        "op": "trim",
        "clip": conflict["clip"],
        "edge": conflict["edge"],
        "delta": applied_delta,
        "_scene": clip["scene_id"],
    }
    del conflicts[body.index]
    applied_doc["conflicts"] = conflicts
    # entra na pilha de desfazer como qualquer edição: desfazer volta ao conflito pendente, e o
    # refazer (que reaplica o aparo) sabe qual conflito tirar da lista pelo `_conflict`
    op["_conflict"] = conflict
    history = record(_history(draft), op, inverse_of(applied_doc, draft.document))
    await _check_audio(session, draft, applied_doc)
    draft = await _record_edit(session, draft, applied_doc, history, op)
    await _sync_audio(session, context.project_id, draft)
    await _commit(session)
    return _out(draft)
