"""Job `timeline.build`: monta a timeline 16:9 a partir do áudio mestre medido e congela um render.

Os tempos vêm de `audio_masters.scene_boundaries` (medidos no áudio real), nunca do roteiro. A grade
de quadros (ADR-004) define onde cada cena começa e quantos quadros ocupa. Cada cena vira um job
`render.segment` na fila que exige capacidade `ffmpeg`. As legendas saem dos tempos por palavra da
narração, agrupados por cena com `chunk_cues` (F1-T18).
"""

import uuid
from typing import Any, Literal

from sqlalchemy import func, select

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.voiceover import Voiceover
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.render.captions import WordSpan, chunk_cues
from autochannel.render.framegrid import build_frame_grid
from autochannel.render.profile import profile_from_settings
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
    timeline_hash,
)
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService

VARIANT: Literal["long_16x9"] = "long_16x9"


def _scene_captions(
    word_rows: list[dict[str, Any]], scene_id: uuid.UUID, duration_s: float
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
        for cue in chunk_cues(words)
        if cue.start_s < duration_s
    ]


@job_handler("timeline.build")
async def build_timeline(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    variant = str(payload.get("variant", VARIANT))
    if variant != VARIANT:
        raise PermanentError("timeline.variant", "só o formato 16:9 existe no MVP")

    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        if production.current_script_id is None:
            raise PermanentError("script.not_found", "gere o roteiro antes da timeline")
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
        scenes_by_id = {
            scene.id: scene
            for scene in (
                await session.execute(
                    select(Scene).where(Scene.script_id == production.current_script_id)
                )
            )
            .scalars()
            .all()
        }

        clips: list[Clip] = []
        for entry in boundaries:
            scene = scenes_by_id.get(uuid.UUID(str(entry["scene_id"])))
            if scene is None:
                raise PermanentError("timeline.scene_mismatch", "o áudio não bate com as cenas")
            if scene.resolved_asset_id is None:
                raise PermanentError(
                    "timeline.missing_clip", f"cena {scene.position + 1} sem clipe"
                )
            asset = await session.get(Asset, scene.resolved_asset_id)
            if asset is None:
                raise PermanentError(
                    "timeline.missing_clip", f"cena {scene.position + 1} sem clipe"
                )
            motion: Literal["fit", "ken_burns"] = "ken_burns" if asset.kind == "image" else "fit"
            clips.append(Clip(asset_id=asset.id, in_s=0.0, motion=motion))

        if not boundaries:
            raise PermanentError("audio_master.no_scenes", "o áudio mestre não tem fronteiras")
        boundary_times = [float(b["start_s"]) for b in boundaries]
        boundary_times.append(float(boundaries[-1]["end_s"]))

        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        profile = profile_from_settings(
            RenderSettings.model_validate(render_values),
            VideoSettings.model_validate(video_values),
        )
        audio_asset_id = master.asset_id
        audio_duration = master.duration_s
        scene_ids = [uuid.UUID(str(b["scene_id"])) for b in boundaries]
        word_rows = list(
            await session.scalar(
                select(Voiceover.word_timings).where(
                    Voiceover.production_id == production_id,
                    Voiceover.script_id == production.current_script_id,
                )
            )
            or []
        )
        project_id = project.id

    try:
        grid = build_frame_grid(boundary_times, profile.fps)
    except ValueError as error:
        raise PermanentError("timeline.invalid_boundaries", str(error)) from error

    entries = [
        SceneEntry(
            scene_id=scene_id,
            index=index,
            start_frame=start,
            frame_count=count,
            clip=clip,
            captions=_scene_captions(word_rows, scene_id, count / profile.fps),
        )
        for index, ((start, count), scene_id, clip) in enumerate(
            zip(grid, scene_ids, clips, strict=True)
        )
    ]
    timeline = Timeline(
        variant=VARIANT,
        profile=TimelineProfile(width=profile.width, height=profile.height, fps=profile.fps),
        audio=TimelineAudio(asset_id=audio_asset_id, duration_s=audio_duration),
        scenes=entries,
        total_frames=sum(count for _, count in grid),
    )
    document = timeline.model_dump(mode="json")
    digest = timeline_hash(timeline)

    async with ctx.session_factory() as session:
        latest = await session.scalar(
            select(func.max(Render.version)).where(
                Render.production_id == production_id, Render.variant == VARIANT
            )
        )
        now = utcnow()
        render = Render(
            project_id=project_id,
            production_id=production_id,
            variant=VARIANT,
            version=int(latest or 0) + 1,
            timeline=document,
            timeline_hash=digest,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        session.add(render)
        await session.flush()
        render_id, version = render.id, render.version
        for scene_id in scene_ids:
            await enqueue(
                session,
                "render.segment",
                {
                    "production_id": str(production_id),
                    "render_id": str(render.id),
                    "scene_id": str(scene_id),
                },
                now=now,
                project_id=project_id,
                required_capability=Capability.FFMPEG,
                idempotency_key=f"render.segment:{render.id}:{scene_id}",
            )
        await session.commit()

    return {
        "render_id": str(render_id),
        "version": version,
        "scenes": len(entries),
        "total_frames": timeline.total_frames,
        "timeline_hash": digest,
    }
