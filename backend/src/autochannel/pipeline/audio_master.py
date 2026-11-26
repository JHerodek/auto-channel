"""Job `audio.master`: narração das cenas em áudio mestre, com fronteiras e grade de quadros.

Lê os `scene_audio` da narração, normaliza cada cena, mede as fronteiras pelo número de amostras e
mixa (com trilha opcional e ducking). O FLAC vai para o storage e a linha `audio_masters` guarda as
fronteiras e a grade de quadros. Cache: mesmo `content_hash` (insumos + parâmetros de mixagem) não
refaz o FFmpeg.

Com rascunho do editor em dia com a narração (ADR-019), o mestre segue o documento: ajustes de
mixagem, volumes e, quando aparar, excluir, mover ou dividir mudaram duração ou ordem, a narração é
cortada e reordenada por clipe (`domain.timeline_audio`). Cada peça tem exatamente os quadros do
clipe, e as fronteiras são medidas de novo nas peças, então vídeo = áudio por construção (ADR-004).
O job lê o rascunho atual quando roda: o payload não leva a mixagem. Transição de vídeo entre
dois clipes vira crossfade de áudio da mesma duração, centrado na fronteira (sem mudar o total).
"""

import asyncio
import hashlib
import itertools
import json
import shutil
import tempfile
import uuid
import wave
from pathlib import Path
from typing import Any

from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_audio import (
    BaseScenes,
    check_audio_plan,
    editor_mix,
    piece_cuts,
)
from autochannel.domain.timeline_doc import Doc
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.timeline_mix import (
    current_draft,
    draft_base_scenes,
    master_base_scenes,
    normalize_base,
)
from autochannel.render import audio_master as render_audio
from autochannel.render.framegrid import build_frame_grid
from autochannel.render.profile import build_profile
from autochannel.settings.schemas import AudioSettings, RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

VARIANT = "long_16x9"
SHORT_VARIANT = "short_9x16"  # áudio mestre próprio do Short (F3-T01)
SAMPLE_BYTES = 4  # WAV normalizado: estéreo, 16 bits


AUDIO_TUNING_DEFAULTS = {"duck_threshold": 0.05, "duck_ratio": 8.0}


def mix_tuning(overrides: dict[str, Any] | None, music_volume: float, fps: int) -> dict[str, float]:
    """Ajustes da mixagem: os do documento da timeline (quando vierem) ou os padrões (F3-T19).

    Fades chegam em quadros e viram segundos aqui; quadros são o que a timeline usa.
    """
    values = overrides or {}
    return {
        "music_volume": float(values.get("music_volume", music_volume)),
        "duck_threshold": float(
            values.get("duck_threshold", AUDIO_TUNING_DEFAULTS["duck_threshold"])
        ),
        "duck_ratio": float(values.get("duck_ratio", AUDIO_TUNING_DEFAULTS["duck_ratio"])),
        "fade_in_s": float(values.get("fade_in_frames", 0)) / fps,
        "fade_out_s": float(values.get("fade_out_frames", 0)) / fps,
    }


def scene_narration_volumes(edit: dict[str, Any] | None, scene_ids: list[uuid.UUID]) -> list[float]:
    """Volume de cada narração, na ordem das cenas (1,0 quando a cena não tem ajuste) (F3-T19)."""
    overrides = (edit or {}).get("scene_volumes") or {}
    return [float(overrides.get(str(scene_id), 1.0)) for scene_id in scene_ids]


def content_hash_of(narration_shas: list[str], music_sha: str | None, mix: dict[str, Any]) -> str:
    """Hash dos insumos e dos parâmetros: se algo muda, a mixagem é refeita."""
    payload = {"narrations": narration_shas, "music": music_sha, "mix": mix}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _cut_piece(source: Path, dest: Path, offset: int, total: int) -> None:
    """Peça do mestre: `total` amostras da narração a partir de `offset`, com silêncio no que
    faltar (antes do início, quando `offset` é negativo, ou depois do fim). Corte por amostra no
    WAV normalizado: exato e sem reencode."""
    with wave.open(str(source), "rb") as reader:
        channels, width, rate = reader.getnchannels(), reader.getsampwidth(), reader.getframerate()
        available = reader.getnframes()
        frame_bytes = channels * width
        lead = min(max(-offset, 0), total)
        start = max(offset, 0)
        data = b"\x00" * (lead * frame_bytes)
        if start < available and total > lead:
            reader.setpos(start)
            data += reader.readframes(min(total - lead, available - start))
    data += b"\x00" * (total * frame_bytes - len(data))
    with wave.open(str(dest), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(data)


def _edit_for(
    doc: Doc | None, doc_base: BaseScenes | None, base: BaseScenes
) -> dict[str, Any] | None:
    """Mixagem do editor, se o rascunho está em dia com a narração atual; senão `None` (o mestre
    sai da narração base e o editor faz o *rebase*)."""
    if doc is None:
        return None
    if doc_base is not None and doc_base != base:
        return None
    try:
        check_audio_plan(doc, base)
    except DomainError as error:
        raise PermanentError(error.code, error.title) from error
    return editor_mix(doc, base)


@job_handler("audio.master")
async def build_audio_master(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    variant = str(payload.get("variant", VARIANT))
    build = bool(payload.get("build", True))
    if variant not in (VARIANT, SHORT_VARIANT):
        raise PermanentError("audio_master.variant", "formato de áudio mestre desconhecido")
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        if variant == SHORT_VARIANT:
            short_script_id = await session.scalar(
                select(Script.id)
                .where(Script.production_id == production_id, Script.kind == "short")
                .order_by(Script.version.desc())
                .limit(1)
            )
            if short_script_id is None:
                raise PermanentError("script.short_missing", "gere o roteiro do Short antes")
            voiceover = await session.scalar(
                select(Voiceover).where(
                    Voiceover.production_id == production_id,
                    Voiceover.script_id == short_script_id,
                )
            )
        else:
            # a narração do roteiro longo atual: a do Short convive na mesma produção
            if production.current_script_id is None:
                raise PermanentError("script.not_found", "gere o roteiro antes do áudio mestre")
            voiceover = await session.scalar(
                select(Voiceover).where(
                    Voiceover.production_id == production_id,
                    Voiceover.script_id == production.current_script_id,
                )
            )
        if voiceover is None or not voiceover.scene_audio:
            raise PermanentError("voiceover.missing", "gere a narração antes do áudio mestre")
        narration_assets: list[Asset] = []
        scene_ids: list[uuid.UUID] = []
        for entry in voiceover.scene_audio:
            asset = await session.get(Asset, uuid.UUID(str(entry["asset_id"])))
            if asset is None:
                raise PermanentError("voiceover.stale", "a narração aponta para um áudio que sumiu")
            narration_assets.append(asset)
            scene_ids.append(uuid.UUID(str(entry["scene_id"])))
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        audio_values = (await SettingsService(session).resolve_for("audio", project.id)).values
        video = VideoSettings.model_validate(video_values)
        profile = await build_profile(RenderSettings.model_validate(render_values), video)
        loudness = AudioSettings.model_validate(audio_values).loudness_lufs
        music: Asset | None = None
        if video.music_asset_id:
            music = await session.scalar(
                select(Asset).where(
                    Asset.id == uuid.UUID(video.music_asset_id),
                    Asset.project_id == project.id,
                )
            )
            if music is None or music.kind != "music":
                raise PermanentError("music.not_found", "a trilha escolhida não existe mais")
        existing = await session.scalar(
            select(AudioMaster).where(
                AudioMaster.production_id == production_id, AudioMaster.variant == variant
            )
        )
        # O id da cena entra: o mesmo áudio sob outra cena (roteiro refeito) muda as fronteiras.
        narration_shas = [
            f"{scene_id}:{asset.sha256}"
            for scene_id, asset in zip(scene_ids, narration_assets, strict=True)
        ]
        narration_key = hashlib.sha256("|".join(narration_shas).encode("utf-8")).hexdigest()
        fps = profile.fps
        known_base: BaseScenes | None = None
        if (
            existing is not None
            and (existing.mix_params or {}).get("narration_key") == narration_key
            and (existing.mix_params or {}).get("fps") == fps
        ):
            known_base = master_base_scenes(existing, fps)
        draft = await current_draft(session, production_id, variant)
        doc: Doc | None = None
        doc_base: BaseScenes | None = None
        if draft is not None and int(draft.document.get("fps", 0)) == fps:
            doc = draft.document
            doc_base = await draft_base_scenes(session, doc)
        existing_hash = existing.content_hash if existing is not None else None
        existing_has_asset = existing is not None and existing.asset_id is not None
        narration_paths = [storage.local_path(asset.storage_key) for asset in narration_assets]
        music_path = storage.local_path(music.storage_key) if music else None
        voiceover_id = voiceover.id
        project_id = project.id

    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="audio-master-", dir=ctx.storage_root))
    try:
        wavs: list[Path] = []

        async def normalized() -> list[Path]:
            if not wavs:
                for index, path in enumerate(narration_paths):
                    wav = work_dir / f"scene-{index}.wav"
                    await render_audio.normalize_to_wav(path, wav)
                    wavs.append(wav)
            return wavs

        # 2) narração base (cena a cena): a do mestre anterior, se a narração não mudou
        base = known_base
        if base is None:
            base_times = await render_audio.measure_scene_boundaries(await normalized())
            base = [
                [str(scene_id), count]
                for scene_id, (_, count) in zip(
                    scene_ids, build_frame_grid(base_times, fps), strict=True
                )
            ]
        base = normalize_base(base) or []
        edit = _edit_for(doc, doc_base, base)
        pieces = (edit or {}).get("pieces")
        tuning = mix_tuning((edit or {}).get("tuning"), video.music_volume, fps)
        narration_volumes = (
            [float(piece["volume"]) for piece in pieces]
            if pieces
            else scene_narration_volumes(edit, scene_ids)
        )
        crossfades = [int(frames) for frames in (edit or {}).get("crossfades") or []]
        mix = {
            "narration_volumes": narration_volumes,
            "loudness_lufs": loudness,
            **tuning,
            "music_asset_id": str(music.id) if music else None,
            "fps": fps,
            "narration_key": narration_key,
            "base_scenes": base,
            "edit": edit,
        }
        if any(crossfades):
            # receita do crossfade: muda a curva ou o alinhamento, muda o hash (refaz a mixagem)
            mix["crossfade"] = {"curve": render_audio.CROSSFADE_CURVE, "align": "center"}
        digest = content_hash_of(narration_shas, music.sha256 if music else None, mix)
        if existing_hash == digest and existing_has_asset:
            if build:
                await _enqueue_timeline(ctx, production_id, project_id, variant)
            return {"cached": True, "content_hash": digest}

        # 3) peças (cortes do editor ou cenas inteiras), fronteiras medidas nelas e mixagem
        sources = await normalized()
        overlaps: list[int] = []
        rolls: list[int] = []  # amostras de sobra (crossfade) em cada arquivo de peça
        if pieces:
            inputs: list[Path] = []
            index_of = {str(scene_id): i for i, scene_id in enumerate(scene_ids)}
            cuts = piece_cuts(
                pieces, crossfades or [0] * (len(pieces) - 1), fps, render_audio.SAMPLE_RATE
            )
            for number, (piece, cut) in enumerate(zip(pieces, cuts, strict=True)):
                dest = work_dir / f"piece-{number}.wav"
                source = sources[index_of[str(piece["scene_id"])]]
                await asyncio.to_thread(_cut_piece, source, dest, cut.source_start, cut.samples)
                inputs.append(dest)
            rolls = [cut.head + cut.tail for cut in cuts]
            overlaps = [left.tail + right.head for left, right in itertools.pairwise(cuts)]
            labels = [str(piece["scene_id"]) for piece in pieces]
            clip_ids = [str(clip["id"]) for clip in (doc or {}).get("clips", [])]
        else:
            inputs = sources
            labels = [str(scene_id) for scene_id in scene_ids]
            clip_ids = []
        # fronteiras medidas nos arquivos; as sobras do crossfade não ocupam lugar no mestre
        counts = await render_audio.measure_sample_counts(inputs)
        if rolls:
            counts = [count - roll for count, roll in zip(counts, rolls, strict=True)]
        boundaries = render_audio.boundaries_from_counts(counts)
        total_s = boundaries[-1]
        grid = build_frame_grid(boundaries, fps)
        if pieces and [count for _, count in grid] != [int(p["frame_count"]) for p in pieces]:
            raise PermanentError(
                "audio_master.grid_mismatch", "as peças do áudio não caem nos quadros dos clipes"
            )
        master_path = work_dir / "master.flac"
        await render_audio.mix_master(
            inputs,
            master_path,
            total_s=total_s,
            loudness_lufs=loudness,
            music=music_path,
            **tuning,
            narration_volumes=narration_volumes,
            crossfade_samples=overlaps if any(overlaps) else None,
        )
        scene_boundaries: list[dict[str, Any]] = []
        for index, (label, (start, count)) in enumerate(zip(labels, grid, strict=True)):
            boundary: dict[str, Any] = {
                "scene_id": label,
                "start_s": boundaries[index],
                "end_s": boundaries[index + 1],
                "start_frame": start,
                "frame_count": count,
            }
            if clip_ids:
                boundary["clip_id"] = clip_ids[index]
            scene_boundaries.append(boundary)
        # 4) grava o FLAC e a linha do áudio mestre; o FLAC é o único arquivo final
        async with ctx.session_factory() as session:
            master_asset = await ingest(
                session,
                storage,
                project_id,
                master_path,
                "audio",
                source={"role": "audio_master", "content_hash": digest},
                retention="until_published",
                delete_source=True,
                duration_s=total_s,
            )
            row = await session.scalar(
                select(AudioMaster).where(
                    AudioMaster.production_id == production_id, AudioMaster.variant == variant
                )
            )
            now = utcnow()
            if row is None:
                row = AudioMaster(
                    project_id=project_id,
                    production_id=production_id,
                    variant=variant,
                    created_at=now,
                )
                session.add(row)
            row.voiceover_id = voiceover_id
            row.music_asset_id = music.id if music else None
            row.mix_params = mix
            row.asset_id = master_asset.id
            row.duration_s = total_s
            row.scene_boundaries = scene_boundaries
            row.content_hash = digest
            row.updated_at = now
            await session.commit()
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    if build:
        await _enqueue_timeline(ctx, production_id, project_id, variant)
    return {
        "cached": False,
        "content_hash": digest,
        "duration_s": total_s,
        "scenes": len(grid),
        "edited": bool(pieces),
    }


async def _enqueue_timeline(
    ctx: JobContext, production_id: uuid.UUID, project_id: uuid.UUID, variant: str
) -> None:
    """Uma montagem por execução deste job: a chave leva o id do job, então refazer o mesmo
    mestre depois de outro (A→B→A) volta a montar, e o retry do mesmo job não duplica."""
    async with ctx.session_factory() as session:
        await enqueue(
            session,
            "timeline.build",
            {"production_id": str(production_id), "variant": variant},
            now=utcnow(),
            project_id=project_id,
            idempotency_key=f"timeline.build:{production_id}:{variant}:{ctx.job_id}",
        )
        await session.commit()
