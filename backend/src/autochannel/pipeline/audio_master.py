"""Job `audio.master`: narração das cenas em áudio mestre, com fronteiras e grade de quadros.

Lê os `scene_audio` da narração, normaliza cada cena, mede as fronteiras pelo número de amostras e
mixa (com trilha opcional e ducking). O FLAC vai para o storage e a linha `audio_masters` guarda as
fronteiras e a grade de quadros. Cache: mesmo `content_hash` (insumos + parâmetros de mixagem) não
refaz o FFmpeg; só reenfileira a timeline.
"""

import hashlib
import json
import shutil
import tempfile
import uuid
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
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.render import audio_master as render_audio
from autochannel.render.framegrid import build_frame_grid
from autochannel.render.profile import build_profile
from autochannel.settings.schemas import AudioSettings, RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

VARIANT = "long_16x9"
SHORT_VARIANT = "short_9x16"  # áudio mestre próprio do Short (F3-T01)


AUDIO_TUNING_DEFAULTS = {"duck_threshold": 0.05, "duck_ratio": 8.0}


def mix_tuning(payload: dict[str, Any], music_volume: float, fps: int) -> dict[str, float]:
    """Ajustes da mixagem: os do documento da timeline (quando vierem) ou os padrões (F3-T19).

    Fades chegam em quadros e viram segundos aqui; quadros são o que a timeline usa.
    """
    overrides = payload.get("mix") or {}
    return {
        "music_volume": float(overrides.get("music_volume", music_volume)),
        "duck_threshold": float(
            overrides.get("duck_threshold", AUDIO_TUNING_DEFAULTS["duck_threshold"])
        ),
        "duck_ratio": float(overrides.get("duck_ratio", AUDIO_TUNING_DEFAULTS["duck_ratio"])),
        "fade_in_s": float(overrides.get("fade_in_frames", 0)) / fps,
        "fade_out_s": float(overrides.get("fade_out_frames", 0)) / fps,
    }


def scene_narration_volumes(payload: dict[str, Any], scene_ids: list[uuid.UUID]) -> list[float]:
    """Volume de cada narração, na ordem das cenas (1,0 quando a cena não tem ajuste) (F3-T19)."""
    overrides = (payload.get("mix") or {}).get("scene_volumes") or {}
    return [float(overrides.get(str(scene_id), 1.0)) for scene_id in scene_ids]


def content_hash_of(narration_shas: list[str], music_sha: str | None, mix: dict[str, Any]) -> str:
    """Hash dos insumos e dos parâmetros: se algo muda, a mixagem é refeita."""
    payload = {"narrations": narration_shas, "music": music_sha, "mix": mix}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


@job_handler("audio.master")
async def build_audio_master(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    variant = str(payload.get("variant", VARIANT))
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
            voiceover = await session.scalar(
                select(Voiceover).where(Voiceover.production_id == production_id)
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
            music = await session.get(Asset, uuid.UUID(video.music_asset_id))
            if music is None or music.kind != "music":
                raise PermanentError("music.not_found", "a trilha escolhida não existe mais")
        tuning = mix_tuning(payload, video.music_volume, profile.fps)
        narration_volumes = scene_narration_volumes(payload, scene_ids)
        mix = {
            "narration_volumes": narration_volumes,
            "loudness_lufs": loudness,
            **tuning,
            "music_asset_id": str(music.id) if music else None,
            "fps": profile.fps,
        }
        digest = content_hash_of(
            # O id da cena entra: o mesmo áudio sob outra cena (roteiro refeito) muda as fronteiras.
            [
                f"{scene_id}:{asset.sha256}"
                for scene_id, asset in zip(scene_ids, narration_assets, strict=True)
            ],
            music.sha256 if music else None,
            mix,
        )
        existing = await session.scalar(
            select(AudioMaster).where(
                AudioMaster.production_id == production_id, AudioMaster.variant == variant
            )
        )
        cached = existing is not None and existing.content_hash == digest and existing.asset_id
        narration_paths = [storage.local_path(asset.storage_key) for asset in narration_assets]
        music_path = storage.local_path(music.storage_key) if music else None
        voiceover_id = voiceover.id
        project_id = project.id
        fps = profile.fps

    if cached:
        await _enqueue_timeline(ctx, production_id, project_id, digest, variant)
        return {"cached": True, "content_hash": digest}

    # 2) normaliza, mede e mixa (fora da sessão, dentro de uma pasta de trabalho)
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="audio-master-", dir=ctx.storage_root))
    try:
        wavs: list[Path] = []
        for index, path in enumerate(narration_paths):
            wav = work_dir / f"scene-{index}.wav"
            await render_audio.normalize_to_wav(path, wav)
            wavs.append(wav)
        boundaries = await render_audio.measure_scene_boundaries(wavs)
        total_s = boundaries[-1]
        grid = build_frame_grid(boundaries, fps)
        master_path = work_dir / "master.flac"
        await render_audio.mix_master(
            wavs,
            master_path,
            total_s=total_s,
            loudness_lufs=loudness,
            music=music_path,
            **tuning,
            narration_volumes=narration_volumes,
        )
        scene_boundaries = [
            {
                "scene_id": str(scene_id),
                "start_s": boundaries[index],
                "end_s": boundaries[index + 1],
                "start_frame": start,
                "frame_count": count,
            }
            for index, (scene_id, (start, count)) in enumerate(zip(scene_ids, grid, strict=True))
        ]
        # 3) grava o FLAC e a linha do áudio mestre; o FLAC é o único arquivo final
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

    await _enqueue_timeline(ctx, production_id, project_id, digest, variant)
    return {"cached": False, "content_hash": digest, "duration_s": total_s, "scenes": len(grid)}


async def _enqueue_timeline(
    ctx: JobContext, production_id: uuid.UUID, project_id: uuid.UUID, digest: str, variant: str
) -> None:
    async with ctx.session_factory() as session:
        await enqueue(
            session,
            "timeline.build",
            {"production_id": str(production_id), "variant": variant},
            now=utcnow(),
            project_id=project_id,
            idempotency_key=f"timeline.build:{production_id}:{variant}:{digest}",
        )
        await session.commit()
