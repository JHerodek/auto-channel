"""Job `timeline.build`: monta a timeline 16:9 a partir do áudio mestre medido e congela um render.

Os tempos vêm de `audio_masters.scene_boundaries` (medidos no áudio real), nunca do roteiro. A grade
de quadros (ADR-004) define onde cada cena começa e quantos quadros ocupa. Cada cena vira um job
`render.segment` na fila que exige capacidade `ffmpeg`. As legendas saem dos tempos por palavra da
narração, agrupados por cena com `chunk_cues` (F1-T18).
"""

import uuid
from dataclasses import replace
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories.render_segments import known_segment_assets
from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_audio import editor_mix
from autochannel.domain.timeline_doc import validate_doc
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.pipeline.timeline_mix import (
    RETRY_WHILE_AUDIO_PENDING,
    audio_job_pending,
    current_draft,
    draft_audio_base,
    enqueue_remix,
    refresh_clip_assets,
    wanted_differs,
)
from autochannel.render.captions import WordSpan, caption_style_from_brand, chunk_cues
from autochannel.render.diff import plan_render
from autochannel.render.framegrid import build_frame_grid
from autochannel.render.junctions import build_montage
from autochannel.render.profile import build_profile, variant_size
from autochannel.render.range import cut_span, slice_timeline, widen_for_transitions
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    TextItem,
    Timeline,
    TimelineAudio,
    TimelineProfile,
    Transition,
    VideoCut,
    timeline_hash,
)
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService

VARIANT: Literal["long_16x9"] = "long_16x9"
RANGE_VARIANT = "range"  # renders de trecho ficam fora do histórico do editor (F3-T21)
SHORT_VARIANT: Literal["short_9x16"] = "short_9x16"
SHORT_CAPTION_CHARS = 26  # legendas maiores e mais curtas no 9:16 (F3-T01)
LONG_CAPTION_CHARS = 42


def _shift_captions(captions: list[Caption], head_s: float, duration_s: float) -> list[Caption]:
    """Cues de uma cena no tempo de um trecho que começa `head_s` depois do início da cena e tem
    `duration_s` de duração. Cues fora do trecho saem; os que o atravessam são cortados nas bordas.
    """
    shifted: list[Caption] = []
    for cue in captions:
        start = max(0.0, cue.start_s - head_s)
        end = min(duration_s, cue.end_s - head_s)
        if end <= start:
            continue
        shifted.append(Caption(start_s=start, end_s=end, text=cue.text))
    return shifted


def _scene_captions(
    word_rows: list[dict[str, Any]],
    scene_id: uuid.UUID,
    duration_s: float,
    max_chars: int = LONG_CAPTION_CHARS,
) -> list[Caption]:
    """Cues da cena em tempo local. Tempos além da duração do segmento são cortados."""
    words = [
        WordSpan(str(row["w"]), float(row["start"]), float(row["end"]))
        for row in word_rows
        if str(row.get("scene")) == str(scene_id)
    ]
    return [
        Caption(
            start_s=min(cue.start_s, duration_s),
            end_s=min(cue.end_s, duration_s),
            text=cue.text,
        )
        for cue in chunk_cues(words, max_chars=max_chars)
        if cue.start_s < duration_s
    ]


async def _clips_from_scenes(
    session: AsyncSession, boundaries: list[dict[str, Any]], script_id: uuid.UUID
) -> tuple[list[Clip], dict[uuid.UUID, str], list[uuid.UUID]]:
    """Um clipe por fronteira do áudio mestre, na ordem da narração."""
    scenes_by_id = {
        scene.id: scene
        for scene in (await session.execute(select(Scene).where(Scene.script_id == script_id)))
        .scalars()
        .all()
    }
    clips: list[Clip] = []
    clip_sha_by_asset: dict[uuid.UUID, str] = {}
    scene_ids: list[uuid.UUID] = []
    for entry in boundaries:
        scene = scenes_by_id.get(uuid.UUID(str(entry["scene_id"])))
        if scene is None:
            raise PermanentError("timeline.scene_mismatch", "o áudio não bate com as cenas")
        if scene.resolved_asset_id is None:
            raise PermanentError("timeline.missing_clip", f"cena {scene.position + 1} sem clipe")
        asset = await session.get(Asset, scene.resolved_asset_id)
        if asset is None:
            raise PermanentError("timeline.missing_clip", f"cena {scene.position + 1} sem clipe")
        _require_known_duration(asset)
        motion: Literal["fit", "ken_burns"] = "ken_burns" if asset.kind == "image" else "fit"
        clips.append(Clip(asset_id=asset.id, in_s=0.0, motion=motion))
        clip_sha_by_asset[asset.id] = asset.sha256
        scene_ids.append(scene.id)
    return clips, clip_sha_by_asset, scene_ids


async def _requested_draft(
    session: AsyncSession, production_id: uuid.UUID, payload: dict[str, Any]
) -> TimelineDraft | None:
    """Rascunho pedido pelo editor (`draft_id`), sempre da mesma produção."""
    raw = payload.get("draft_id")
    if raw is None:
        return None
    draft = await session.scalar(
        select(TimelineDraft).where(
            TimelineDraft.id == uuid.UUID(str(raw)),
            TimelineDraft.production_id == production_id,
        )
    )
    if draft is None:
        raise PermanentError("timeline.draft_not_found", "o rascunho não existe nesta produção")
    return draft


def _texts_from_draft(draft: TimelineDraft | None) -> list[TextItem]:
    """Textos do rascunho em quadros globais; sem rascunho, nenhum texto."""
    if draft is None:
        return []
    return [
        TextItem(
            id=str(item["id"]),
            start_frame=int(item["start_frame"]),
            frame_count=int(item["frame_count"]),
            text=str(item["text"]),
            preset=item["preset"],
        )
        for item in draft.document.get("texts", [])
    ]


async def _clips_from_draft(
    session: AsyncSession, draft: TimelineDraft, project_id: uuid.UUID, *, validate: bool = True
) -> tuple[
    list[tuple[int, int]],
    list[Clip],
    dict[uuid.UUID, str],
    list[uuid.UUID],
    list[Transition | None],
]:
    """Clipes do documento editado (não do roteiro): grade, clipes, hashes, cenas e transições."""
    document = draft.document
    if validate:
        try:
            validate_doc(document)
        except DomainError as error:
            raise PermanentError("timeline.invalid_draft", error.title) from error
    fps = int(document["fps"])
    grid: list[tuple[int, int]] = []
    clips: list[Clip] = []
    clip_sha_by_asset: dict[uuid.UUID, str] = {}
    scene_ids: list[uuid.UUID] = []
    transition_by_from: dict[str, Transition] = {
        str(item["from_clip"]): Transition(
            kind=item["kind"], duration_s=int(item["frame_count"]) / fps
        )
        for item in document.get("transitions", [])
    }
    transitions_out: list[Transition | None] = []
    for doc_clip in document["clips"]:
        transitions_out.append(transition_by_from.get(str(doc_clip["id"])))
        asset = await session.get(Asset, uuid.UUID(str(doc_clip["asset_id"])))
        if asset is None or asset.project_id != project_id:
            raise PermanentError("timeline.missing_clip", f"clipe {doc_clip['id']} sem arquivo")
        _require_known_duration(asset)
        motion: Literal["fit", "ken_burns"] = "ken_burns" if asset.kind == "image" else "fit"
        grid.append((int(doc_clip["start_frame"]), int(doc_clip["frame_count"])))
        in_frame = int(doc_clip["in_frame"])
        # `in_frame` é a posição na fonte (também no loop): o laço do render começa no início
        # da cena, e o trecho entra nele nessa posição. Por isso não se reduz módulo a fonte.
        # `scene_offset` é a posição dentro da cena (aparo de início, 2ª metade de uma divisão ou
        # trecho): legendas e zoom continuam dali, como a narração do mestre (ADR-019)
        zoom_frames = doc_clip.get("zoom_frames") or doc_clip.get("scene_frames")
        clips.append(
            Clip(
                asset_id=asset.id,
                in_s=in_frame / fps,
                motion=motion,
                head_frames=int(doc_clip.get("scene_offset", 0)),
                zoom_total_frames=int(zoom_frames) if zoom_frames else None,
            )
        )
        clip_sha_by_asset[asset.id] = asset.sha256
        scene_ids.append(uuid.UUID(str(doc_clip["scene_id"])))
    return grid, clips, clip_sha_by_asset, scene_ids, transitions_out


async def _audio_follows(
    session: AsyncSession, draft: TimelineDraft, master: AudioMaster
) -> dict[str, Any] | Literal["stale"] | None:
    """`None` se o áudio mestre já segue o rascunho; `"stale"` se o rascunho é de uma narração
    anterior; senão, a mixagem que o mestre precisa aplicar (ADR-019)."""
    base = await draft_audio_base(session, draft.document, master)
    if base is None:
        return "stale"
    wanted = editor_mix(draft.document, base)
    return wanted if wanted_differs(wanted, master) else None


def _require_known_duration(asset: Asset) -> None:
    """Vídeo sem duração medida não tem como saber se o laço está certo: recusa (F3-T21)."""
    if asset.kind == "video" and not asset.duration_s:
        raise PermanentError("timeline.clip_duration_unknown", "um clipe de vídeo não tem duração")


@job_handler("timeline.build")
async def build_timeline(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Monta a timeline. Um trecho que falha antes de montar deixa um render `failed`, para que o
    editor veja a falha em vez de ver o trecho anterior como pronto (F3-T21)."""
    try:
        return await _build_timeline(ctx, payload)
    except PermanentError:
        if payload.get("range") is not None:
            await _record_failed_range(ctx, payload)
        raise
    except ValidationError as error:
        # documento que o render não aceita (ex.: texto vazio gravado antes da validação): repetir
        # não muda nada, então a falha é permanente e fica registrada como as outras
        if payload.get("range") is not None:
            await _record_failed_range(ctx, payload)
        raise PermanentError(
            "timeline.invalid_document", "a timeline tem itens que o render não aceita"
        ) from error


async def _record_failed_range(ctx: JobContext, payload: dict[str, Any]) -> None:
    production_id = uuid.UUID(str(payload["production_id"]))
    rng = payload["range"]
    async with ctx.session_factory() as session:
        draft = await session.get(TimelineDraft, uuid.UUID(str(payload["draft_id"])))
        fps = int(draft.document["fps"]) if draft is not None else 30
        version = int(
            await session.scalar(
                select(func.coalesce(func.max(Render.version), 0) + 1).where(
                    Render.production_id == production_id, Render.variant == RANGE_VARIANT
                )
            )
            or 1
        )
        now = utcnow()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=ctx.project_id,
                production_id=production_id,
                variant=RANGE_VARIANT,
                version=version,
                # só o necessário para o status do trecho: sem arquivo, sem segmentos
                timeline={
                    "version": 1,
                    "variant": "long_16x9",
                    "profile": {"width": 0, "height": 0, "fps": fps},
                    "audio": {
                        "asset_id": str(uuid.UUID(int=0)),
                        "duration_s": 0.0,
                        "cut_start_s": int(rng["start_frame"]) / fps,
                        "cut_duration_s": (int(rng["end_frame"]) - int(rng["start_frame"])) / fps,
                    },
                    "scenes": [],
                    "total_frames": int(rng["end_frame"]) - int(rng["start_frame"]),
                },
                timeline_hash="0" * 64,
                status="failed",
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()


async def _build_timeline(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    variant = str(payload.get("variant", VARIANT))
    if variant not in (VARIANT, SHORT_VARIANT):
        raise PermanentError("timeline.variant", "formato de timeline desconhecido")
    is_short = variant == SHORT_VARIANT

    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        if is_short:
            # O Short tem roteiro, narração e áudio mestre próprios (F3-T01).
            script_id = await session.scalar(
                select(Script.id)
                .where(Script.production_id == production_id, Script.kind == "short")
                .order_by(Script.version.desc())
                .limit(1)
            )
            if script_id is None:
                raise PermanentError("script.short_missing", "gere o roteiro do Short antes")
        else:
            if production.current_script_id is None:
                raise PermanentError("script.not_found", "gere o roteiro antes da timeline")
            script_id = production.current_script_id
        master = await session.scalar(
            select(AudioMaster).where(
                AudioMaster.production_id == production_id, AudioMaster.variant == variant
            )
        )
        if master is None:
            raise PermanentError("audio_master.missing", "gere o áudio mestre antes da timeline")
        if master.asset_id is None:
            raise PermanentError(
                "audio_master.not_rendered", "o áudio mestre ainda não foi gravado"
            )

        boundaries = sorted(master.scene_boundaries, key=lambda b: float(b["start_s"]))
        draft = await _requested_draft(session, production_id, payload)
        range_cut = payload.get("range")
        if range_cut is None:
            # Render final: sai do rascunho atual do editor, se houver (ADR-019). Um rascunho de
            # narração anterior espera o rebase do editor; até lá, o final sai do roteiro.
            explicit = draft is not None
            if draft is None:
                draft = await current_draft(session, production_id, variant)
            if draft is not None:
                outcome = await _audio_follows(session, draft, master)
                if outcome == "stale":
                    if explicit:
                        raise PermanentError(
                            "timeline.draft_stale",
                            "a narração mudou depois da edição; abra o editor para reaplicar",
                        )
                    draft = None
                elif outcome is not None:
                    # o mestre ainda não segue o documento: refaz o áudio, que monta de novo
                    await enqueue_remix(
                        session,
                        project_id=project.id,
                        production_id=production_id,
                        variant=variant,
                        master=master,
                        wanted=outcome,
                        build=True,
                    )
                    await session.commit()
                    return {"deferred": "audio.master"}
                else:
                    refreshed, changed = await refresh_clip_assets(session, draft.document)
                    if changed:
                        # clipe trocado na cena depois da edição: o final usa o clipe atual
                        draft = TimelineDraft(id=draft.id, document=refreshed)
            elif ((master.mix_params or {}).get("edit") or {}).get("pieces"):
                raise PermanentError(
                    "timeline.audio_edited_without_draft",
                    "o áudio mestre segue uma edição que não existe mais; refaça o áudio",
                )
        render_variant: str = variant
        cut_start_s = 0.0
        range_video_cut: VideoCut | None = None
        range_audio_s: float | None = None
        if range_cut is not None:
            if draft is None:
                raise PermanentError("timeline.range_needs_draft", "o trecho precisa do rascunho")
            start_frame, end_frame = int(range_cut["start_frame"]), int(range_cut["end_frame"])
            requested_version = payload.get("draft_version")
            if requested_version is not None and int(requested_version) != draft.version:
                raise PermanentError(
                    "timeline.draft_changed",
                    "o rascunho mudou depois do pedido do trecho; peça o trecho de novo",
                )
            outcome = await _audio_follows(session, draft, master)
            if outcome is not None:
                # o mestre ainda não segue o rascunho (remontagem na fila ou rascunho velho)
                if outcome != "stale" and await audio_job_pending(session, production_id):
                    raise DeferredError(
                        "timeline.audio_pending",
                        utcnow() + RETRY_WHILE_AUDIO_PENDING,
                        "o áudio mestre está sendo refeito para esta edição",
                    )
                raise PermanentError(
                    "timeline.audio_mismatch",
                    "o áudio mestre não acompanha o rascunho; refaça o render",
                )
            fps_range = int(draft.document["fps"])
            full_frames = sum(int(clip["frame_count"]) for clip in draft.document["clips"])
            # o rascunho e o áudio mestre têm de ter a mesma duração (±1 quadro), senão o trecho
            # monta com o áudio deslocado; o render final recusaria o mesmo caso
            if abs(full_frames - round(master.duration_s * fps_range)) > 1:
                raise PermanentError(
                    "timeline.audio_mismatch",
                    "o rascunho e o áudio mestre têm durações diferentes; refaça o render",
                )
            # o trecho pede áudio do mestre: não pode passar do fim da narração
            if end_frame / fps_range > master.duration_s + 1 / fps_range:
                raise PermanentError("range.out_of_audio", "o trecho passa do fim da narração")
            try:
                requested = slice_timeline(draft.document, start_frame, end_frame)
                widened_start, widened_end = widen_for_transitions(
                    draft.document, start_frame, end_frame
                )
            except DomainError as error:
                raise PermanentError(error.code, error.title) from error
            # transições que cruzam a borda: o trecho é montado inteiro e o vídeo é cortado de volta
            if (widened_start, widened_end) == (start_frame, end_frame):
                sliced = requested
            else:
                sliced = cut_span(draft.document, widened_start, widened_end)
            # só há corte de vídeo quando o trecho foi alargado (senão a montagem segue em -c copy)
            range_video_cut = (
                VideoCut(offset_frames=start_frame - widened_start, frames=end_frame - start_frame)
                if (widened_start, widened_end) != (start_frame, end_frame)
                else None
            )
            range_audio_s = (end_frame - start_frame) / fps_range
            # rascunho transitório: só leitura, nunca entra na sessão nem vira versão
            draft = TimelineDraft(document=sliced)
            render_variant = RANGE_VARIANT
            cut_start_s = start_frame / fps_range
        transitions_out: list[Transition | None] = []
        if draft is None:
            draft_grid = None
            clips, clip_sha_by_asset, scene_ids = await _clips_from_scenes(
                session, boundaries, script_id
            )
        else:
            (
                draft_grid,
                clips,
                clip_sha_by_asset,
                scene_ids,
                transitions_out,
            ) = await _clips_from_draft(
                session,
                draft,
                project.id,
                # o trecho alargado por transição não segue a regra do editor (F3-T21)
                validate=range_cut is None,
            )
            if any(transition is not None for transition in transitions_out):
                # Junções (F3-T13) ainda não cobrem 9:16 nem Ken Burns: recusa, não
                # renderiza errado.
                if is_short:
                    raise PermanentError(
                        "timeline.transition_short_unsupported",
                        "transições ainda não são suportadas no formato 9:16",
                    )
                if any(clip.motion == "ken_burns" for clip in clips):
                    raise PermanentError(
                        "timeline.transition_image_unsupported",
                        "transições ainda não são suportadas com imagens (Ken Burns)",
                    )

        if not boundaries:
            raise PermanentError("audio_master.no_scenes", "o áudio mestre não tem fronteiras")
        boundary_times = [float(b["start_s"]) for b in boundaries]
        boundary_times.append(float(boundaries[-1]["end_s"]))

        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        profile = await build_profile(
            RenderSettings.model_validate(render_values),
            VideoSettings.model_validate(video_values),
        )
        if is_short:
            width, height = variant_size(variant)
            profile = replace(profile, width=width, height=height)
        if draft is not None and int(draft.document["fps"]) != profile.fps:
            raise PermanentError("timeline.fps_mismatch", "o rascunho é de outro fps")
        video_settings = VideoSettings.model_validate(video_values)
        vertical_mode = video_settings.vertical_mode if is_short else None
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project.id))
        caption_style = caption_style_from_brand(
            kit.colors if kit else None, kit.fonts if kit else None
        )
        audio_asset_id = master.asset_id
        audio_duration = master.duration_s
        if range_cut is not None:
            audio_duration = range_audio_s if range_audio_s is not None else master.duration_s
        word_rows = list(
            await session.scalar(
                select(Voiceover.word_timings).where(
                    Voiceover.production_id == production_id,
                    Voiceover.script_id == script_id,
                )
            )
            or []
        )
        project_id = project.id

    if draft_grid is None:
        try:
            grid = build_frame_grid(boundary_times, profile.fps)
        except ValueError as error:
            raise PermanentError("timeline.invalid_boundaries", str(error)) from error
    else:
        grid = draft_grid

    entries = [
        SceneEntry(
            scene_id=scene_id,
            index=index,
            start_frame=start,
            frame_count=count,
            clip=clip,
            transition_out=transitions_out[index] if transitions_out else None,
            captions=_shift_captions(
                _scene_captions(
                    word_rows,
                    scene_id,
                    # a cena inteira até o fim do trecho: os cues são filtrados em tempo da cena
                    (clip.head_frames + count) / profile.fps,
                    SHORT_CAPTION_CHARS if is_short else LONG_CAPTION_CHARS,
                ),
                clip.head_frames / profile.fps,
                count / profile.fps,
            ),
        )
        for index, ((start, count), scene_id, clip) in enumerate(
            zip(grid, scene_ids, clips, strict=True)
        )
    ]
    timeline = Timeline(
        variant=variant,
        profile=TimelineProfile(width=profile.width, height=profile.height, fps=profile.fps),
        audio=TimelineAudio(
            asset_id=audio_asset_id,
            duration_s=audio_duration,
            cut_start_s=cut_start_s,
            cut_duration_s=audio_duration if render_variant == RANGE_VARIANT else None,
        ),
        scenes=entries,
        # o corte leva os argumentos do mesmo perfil que montou os segmentos (F3-T21)
        video_cut=(
            range_video_cut.model_copy(
                update={"encode_args": [a for a in profile.normalization_args() if a != "-an"]}
            )
            if range_video_cut is not None
            else None
        ),
        total_frames=sum(count for _, count in grid),
        # textos do editor (F3-T12): o render desenha cada um nos segmentos que ele toca
        texts=_texts_from_draft(draft),
    )
    document = timeline.model_dump(mode="json")
    digest = timeline_hash(timeline)

    async with ctx.session_factory() as session:
        latest = await session.scalar(
            select(func.max(Render.version)).where(
                Render.production_id == production_id, Render.variant == render_variant
            )
        )
        now = utcnow()
        render = Render(
            project_id=project_id,
            production_id=production_id,
            variant=render_variant,
            version=int(latest or 0) + 1,
            timeline_draft_id=draft.id if draft is not None and range_cut is None else None,
            timeline=document,
            timeline_hash=digest,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        session.add(render)
        await session.flush()
        render_id, version = render.id, render.version
        # Re-render incremental (F3-T02): cena com hash já pronto reaproveita o asset; só as
        # demais viram `render.segment`. Com tudo em cache, a montagem entra direto na fila.
        known = await known_segment_assets(session, project_id)
        # mesma duração de clipe e mesmos textos que o job `render.segment` usa no hash
        clip_duration_by_asset = {
            asset_id: float(duration or 0.0)
            for asset_id, duration in (
                await session.execute(
                    select(Asset.id, Asset.duration_s).where(
                        Asset.id.in_(list(clip_sha_by_asset)), Asset.project_id == project_id
                    )
                )
            ).all()
        }
        plans = plan_render(
            timeline,
            profile,
            set(known),
            clip_sha256_by_asset=clip_sha_by_asset,
            clip_duration_by_asset=clip_duration_by_asset,
            caption_style=caption_style,
            vertical_mode=vertical_mode,
        )
        pieces = build_montage(timeline)
        for position, (plan, piece) in enumerate(zip(plans, pieces, strict=True)):
            if plan.cached:
                session.add(
                    RenderSegment(
                        project_id=project_id,
                        render_id=render.id,
                        kind=plan.kind,
                        scene_id=plan.scene_id,
                        position=position,
                        frame_count=piece.frame_count,
                        segment_hash=plan.segment_hash,
                        asset_id=known[plan.segment_hash],
                        status="done",
                        created_at=now,
                        updated_at=now,
                    )
                )
                continue
            segment_payload: dict[str, object] = {
                "production_id": str(production_id),
                "render_id": str(render.id),
                "scene_id": str(plan.scene_id),
                "position": position,  # peça única na montagem (o scene_id pode repetir no split)
                "kind": plan.kind,
            }
            if plan.to_scene_id is not None:
                segment_payload["to_scene_id"] = str(plan.to_scene_id)
            await enqueue(
                session,
                "render.segment",
                segment_payload,
                now=now,
                project_id=project_id,
                required_capability=Capability.FFMPEG,
                idempotency_key=f"render.segment:{render.id}:{position}",
            )
        to_render = sum(1 for plan in plans if not plan.cached)
        if plans and to_render == 0:
            render.status = "segments_done"
            await enqueue(
                session,
                "render.assemble",
                {"render_id": str(render.id)},
                now=now,
                project_id=project_id,
                required_capability=Capability.FFMPEG,
                idempotency_key=f"render.assemble:{render.id}",
            )
        await session.commit()

    return {
        "render_id": str(render_id),
        "version": version,
        "scenes": len(entries),
        "total_frames": timeline.total_frames,
        "timeline_hash": digest,
        "to_render": to_render,
    }
