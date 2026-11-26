"""Job `render.segment`: renderiza a cena de uma timeline congelada, com cache por `segment_hash`.

Antes de renderizar, procura um segmento com o mesmo hash em **qualquer render do projeto**: se
achar, só liga o registro ao asset existente (o cache atravessa versões). Quando todas as cenas de
um render têm segmento, o render passa a `segments_done`; quem monta é o `render.assemble` (F1-T19).
"""

import asyncio
import shutil
import tempfile
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.project import Project
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.render.captions import Cue, caption_style_from_brand, write_ass
from autochannel.render.diff import scene_digest
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import (
    SEGMENT_TIMEOUT_S,
    build_segment_args,
    count_frames,
    render_segment,
)
from autochannel.render.ffmpeg.transitions import build_handle_args, build_junction_args
from autochannel.render.hashing import junction_hash, segment_hash
from autochannel.render.junctions import JunctionPiece, Piece, ScenePiece, build_montage
from autochannel.render.overlays import localize
from autochannel.render.profile import RenderProfile, build_profile
from autochannel.render.scene_spec import SceneSpec
from autochannel.render.timeline import TextItem, Timeline
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage
from autochannel.storage.usage import ensure_space

FONTS_DIR = Path(__file__).resolve().parents[1] / "render" / "fonts"


async def _upsert_segment(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    render: Render,
    kind: str,
    scene_id: uuid.UUID,
    position: int,
    frame_count: int,
    digest: str,
    asset_id: uuid.UUID,
) -> None:
    # Uma linha por peça da montagem: a posição é única, o scene_id pode repetir (split).
    row = await session.scalar(
        select(RenderSegment).where(
            RenderSegment.render_id == render.id,
            RenderSegment.position == position,
        )
    )
    now = utcnow()
    if row is None:
        row = RenderSegment(
            project_id=project_id,
            render_id=render.id,
            kind=kind,
            scene_id=scene_id,
            created_at=now,
        )
        session.add(row)
    row.position = position
    row.frame_count = frame_count
    row.segment_hash = digest
    row.asset_id = asset_id
    row.status = "done"
    row.updated_at = now
    await session.flush()


async def _mark_segments_done_if_complete(session: AsyncSession, render: Render) -> None:
    # Cenas aparadas e junções: uma peça por segmento (F3-T13).
    expected = len(build_montage(Timeline.model_validate(render.timeline)))
    done = await session.scalar(
        select(func.count())
        .select_from(RenderSegment)
        .where(RenderSegment.render_id == render.id, RenderSegment.status == "done")
    )
    if done == expected and render.status == "pending":
        render.status = "segments_done"
        render.updated_at = utcnow()
        await enqueue(
            session,
            "render.assemble",
            {"render_id": str(render.id)},
            now=render.updated_at,
            project_id=render.project_id,
            required_capability=Capability.FFMPEG,
            idempotency_key=f"render.assemble:{render.id}",
        )


@dataclass(frozen=True)
class SegmentPlan:
    """Tudo que um segmento precisa para ser renderizado, seja aqui, num agente ou no Lambda (F6).

    `ass_text` é None quando a cena não tem legenda nem texto sobreposto. `cached_asset_id`
    preenchido quer dizer que o cache já resolveu: nada a renderizar, só ligar o registro.
    """

    render_id: uuid.UUID
    project_id: uuid.UUID
    scene_id: uuid.UUID
    position: int
    frame_count: int
    spec: SceneSpec
    profile: RenderProfile
    vertical_mode: str | None
    digest: str
    clip_path: Path
    ass_text: str | None
    cached_asset_id: uuid.UUID | None = None


async def prepare_segment(ctx: JobContext, payload: dict[str, Any]) -> SegmentPlan:
    """Passos de leitura e cache: a cena congelada, o perfil, o hash e a busca no cache."""
    render_id = uuid.UUID(str(payload["render_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    # Peça da montagem (F3-T13). O scene_id pode repetir (split); a posição é a chave certa.
    # Sem posição (chamada antiga, só de cena), usa a primeira peça daquela cena.
    payload_position = payload.get("position")
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura: a cena congelada, o clipe e o perfil
    async with ctx.session_factory() as session:
        render = await session.get(Render, render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        project = await session.get(Project, render.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        montage = build_montage(Timeline.model_validate(render.timeline))
        if payload_position is None:
            position = next(
                (
                    index
                    for index, candidate in enumerate(montage)
                    if isinstance(candidate, ScenePiece) and candidate.scene_id == scene_id
                ),
                -1,
            )
        else:
            position = int(payload_position)
        piece = _piece_at(montage, position, ScenePiece)
        entry = piece.entry
        clip = await session.get(Asset, entry.clip.asset_id)
        if clip is None:
            raise PermanentError("render.clip_missing", "o clipe da cena sumiu")
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        video_settings = VideoSettings.model_validate(video_values)
        profile = await build_profile(RenderSettings.model_validate(render_values), video_settings)
        # O formato da timeline (16:9 ou 9:16, F3-T01) manda no tamanho do segmento.
        tl_profile = render.timeline["profile"]
        profile = replace(profile, width=int(tl_profile["width"]), height=int(tl_profile["height"]))
        vertical_mode = video_settings.vertical_mode if profile.height > profile.width else None
        # textos sobrepostos (F3-T12): só os cortes que caem nesta cena, em tempo local
        overlays = tuple(
            localize(
                [TextItem.model_validate(t) for t in render.timeline.get("texts", [])],
                piece.start_frame,
                entry.frame_count,
                profile.fps,
            )
        )
        clip_path = storage.local_path(clip.storage_key)
        spec = SceneSpec.from_entry(
            entry,
            clip_sha256=clip.sha256,
            clip_path=clip_path,
            clip_duration_s=float(clip.duration_s or 0.0),
            fps=profile.fps,
            overlays=overlays,
        )
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project.id))
        caption_style = caption_style_from_brand(
            kit.colors if kit else None, kit.fonts if kit else None
        )
        digest = segment_hash(spec, profile, caption_style, vertical_mode)
        project_id = project.id

    ass_text: str | None = None
    if spec.captions or spec.overlays:
        cues = [Cue(c.start_s, c.end_s, c.text) for c in spec.captions]
        ass_text = write_ass(cues, profile, caption_style, overlays=spec.overlays)

    # 2) cache entre renders do projeto: mesmo hash, segmento pronto
    async with ctx.session_factory() as session:
        cached_asset = await session.scalar(
            select(RenderSegment.asset_id)
            .where(
                RenderSegment.project_id == project_id,
                RenderSegment.segment_hash == digest,
                RenderSegment.status == "done",
                RenderSegment.asset_id.is_not(None),
            )
            .limit(1)
        )

    return SegmentPlan(
        render_id=render_id,
        project_id=project_id,
        scene_id=scene_id,
        position=position,
        frame_count=entry.frame_count,
        spec=spec,
        profile=profile,
        vertical_mode=vertical_mode,
        digest=digest,
        clip_path=clip_path,
        ass_text=ass_text,
        cached_asset_id=cached_asset,
    )


async def record_cached_segment(ctx: JobContext, plan: SegmentPlan) -> None:
    """Liga o render ao segmento já existente no cache (nenhum FFmpeg roda)."""
    if plan.cached_asset_id is None:
        raise PermanentError("segment.not_cached", "o plano não tem segmento em cache")
    async with ctx.session_factory() as session:
        render = await session.get(Render, plan.render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        await _upsert_segment(
            session,
            project_id=plan.project_id,
            render=render,
            kind="scene",
            scene_id=plan.scene_id,
            position=plan.position,
            frame_count=plan.frame_count,
            digest=plan.digest,
            asset_id=plan.cached_asset_id,
        )
        await _mark_segments_done_if_complete(session, render)
        await session.commit()


async def finalize_segment(ctx: JobContext, plan: SegmentPlan, out: Path) -> uuid.UUID:
    """Entra o MP4 renderizado no storage (`ingest` com apagamento da origem) e liga ao render."""
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    async with ctx.session_factory() as session:
        asset = await ingest(
            session,
            storage,
            plan.project_id,
            out,
            "segment",
            source={"role": "segment", "segment_hash": plan.digest},
            retention="until_published",
            delete_source=True,
            duration_s=plan.spec.frame_count / plan.profile.fps,
            width=plan.profile.width,
            height=plan.profile.height,
        )
        render = await session.get(Render, plan.render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        await _upsert_segment(
            session,
            project_id=plan.project_id,
            render=render,
            kind="scene",
            scene_id=plan.scene_id,
            position=plan.position,
            frame_count=plan.frame_count,
            digest=plan.digest,
            asset_id=asset.id,
        )
        await _mark_segments_done_if_complete(session, render)
        await session.commit()
        return asset.id


def remote_args(plan: SegmentPlan) -> list[str]:
    """Argumentos do FFmpeg com placeholders no lugar dos caminhos (contrato da F6-1).

    `{input0}` é o clipe, `{input1}` a legenda `.ass`, `{fonts}` a pasta de fontes e `{output}`
    a saída. Encoder fixo em `libx264`, para o mesmo segmento sair igual em qualquer lugar.
    """
    spec = replace(plan.spec, clip_path=Path("{input0}"))
    profile = replace(plan.profile, encoder="libx264")
    return build_segment_args(
        spec,
        profile,
        "{output}",
        ass="{input1}" if plan.ass_text is not None else None,
        fonts_dir="{fonts}" if plan.ass_text is not None else None,
        vertical_mode=plan.vertical_mode,
    )


@job_handler("render.segment")
async def render_scene_segment(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    # Disco cheio: adia sem gastar tentativa, em vez de gerar mais arquivos (F1-T28).
    async with ctx.session_factory() as session:
        await ensure_space(session, utcnow())
    if payload.get("kind", "scene") == "junction":
        return await _render_junction(
            ctx,
            LocalStorage(ctx.storage_root),
            uuid.UUID(str(payload["render_id"])),
            int(payload["position"]),
        )

    plan = await prepare_segment(ctx, payload)
    if plan.cached_asset_id is not None:
        await record_cached_segment(ctx, plan)
        return {"cached": True, "segment_hash": plan.digest}

    # Renderiza, confere e grava o segmento
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="segment-", dir=ctx.storage_root))
    try:
        out = work_dir / f"segment-{uuid.uuid4().hex}.mp4"
        ass_path: Path | None = None
        if plan.ass_text is not None:
            ass_path = work_dir / f"captions-{uuid.uuid4().hex}.ass"
            ass_path.write_text(plan.ass_text, encoding="utf-8")
        await render_segment(
            plan.spec,
            plan.profile,
            out,
            ass=ass_path,
            fonts_dir=FONTS_DIR,
            vertical_mode=plan.vertical_mode,
        )
        asset_id = await finalize_segment(ctx, plan, out)
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
    return {"cached": False, "segment_hash": plan.digest, "asset_id": str(asset_id)}


def _piece_at(
    pieces: list[Piece], position: int, kind: type[ScenePiece] | type[JunctionPiece]
) -> Any:
    """Peça da montagem na posição pedida (cena aparada ou junção)."""
    if not 0 <= position < len(pieces) or not isinstance(pieces[position], kind):
        raise PermanentError("render.scene_missing", "a peça não está na montagem do render")
    return pieces[position]


async def _clip_path(
    session: AsyncSession, storage: LocalStorage, asset_id: uuid.UUID
) -> tuple[Path, Asset]:
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise PermanentError("render.clip_missing", "o clipe da cena sumiu")
    return storage.local_path(asset.storage_key), asset


async def _render_junction(
    ctx: JobContext,
    storage: LocalStorage,
    render_id: uuid.UUID,
    position: int,
) -> dict[str, Any]:
    """Segmento J(A,B): a cauda de A e a cabeça de B com `d` quadros cada, e o xfade entre elas."""
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    # 1) leitura: as duas cenas completas (para o hash), o perfil e o formato da junção
    async with ctx.session_factory() as session:
        render = await session.get(Render, render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        project = await session.get(Project, render.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        junction = _piece_at(
            build_montage(Timeline.model_validate(render.timeline)), position, JunctionPiece
        )
        from_id = junction.from_scene_id
        entry_a, entry_b = junction.from_entry, junction.to_entry
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        video_settings = VideoSettings.model_validate(video_values)
        profile = await build_profile(RenderSettings.model_validate(render_values), video_settings)
        tl_profile = render.timeline["profile"]
        profile = replace(profile, width=int(tl_profile["width"]), height=int(tl_profile["height"]))
        vertical_mode = video_settings.vertical_mode if profile.height > profile.width else None
        clip_a_path, clip_a = await _clip_path(session, storage, entry_a.clip.asset_id)
        clip_b_path, clip_b = await _clip_path(session, storage, entry_b.clip.asset_id)
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project.id))
        caption_style = caption_style_from_brand(
            kit.colors if kit else None, kit.fonts if kit else None
        )
        digest_a = scene_digest(
            entry_a,
            profile,
            clip_a.sha256,
            caption_style=caption_style,
            vertical_mode=vertical_mode,
        )
        digest_b = scene_digest(
            entry_b,
            profile,
            clip_b.sha256,
            caption_style=caption_style,
            vertical_mode=vertical_mode,
        )
        digest = junction_hash(digest_a, digest_b, junction.d, junction.kind, profile)
        project_id = project.id

    # 2) cache: a mesma junção já renderizada em outro render do projeto
    async with ctx.session_factory() as session:
        cached_asset = await session.scalar(
            select(RenderSegment.asset_id)
            .where(
                RenderSegment.project_id == project_id,
                RenderSegment.segment_hash == digest,
                RenderSegment.status == "done",
                RenderSegment.asset_id.is_not(None),
            )
            .limit(1)
        )
        if cached_asset is not None:
            render = await session.get(Render, render_id)
            if render is None:
                raise PermanentError("render.not_found", "render não existe")
            await _upsert_segment(
                session,
                project_id=project_id,
                render=render,
                kind="junction",
                scene_id=from_id,
                position=position,
                frame_count=junction.d,
                digest=digest,
                asset_id=cached_asset,
            )
            await _mark_segments_done_if_complete(session, render)
            await session.commit()
            return {"cached": True, "segment_hash": digest}

    # 3) renderiza: cauda de A, cabeça de B (com `d` quadros cada) e o xfade entre elas
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="junction-", dir=ctx.storage_root))
    try:
        a_tail = work_dir / "a_tail.mp4"
        b_head = work_dir / "b_head.mp4"
        out = work_dir / f"junction-{uuid.uuid4().hex}.mp4"
        for source, start_s, target, asset in (
            (clip_a_path, junction.a_tail_from_s, a_tail, clip_a),
            (clip_b_path, junction.b_head_from_s, b_head, clip_b),
        ):
            # Clipe de vídeo mais curto que a janela: repete em loop, como a cena faz.
            remaining = float(asset.duration_s or 0.0) - max(0.0, start_s)
            await run_checked(
                build_handle_args(
                    str(source),
                    start_s,
                    junction.d,
                    profile,
                    str(target),
                    is_image=asset.kind == "image",
                    loop=remaining < junction.d / profile.fps,
                ),
                timeout_s=SEGMENT_TIMEOUT_S,
                binary=ffmpeg_path(),
            )
        await run_checked(
            build_junction_args(
                str(a_tail), str(b_head), str(out), junction.kind, junction.d, profile
            ),
            timeout_s=SEGMENT_TIMEOUT_S,
            binary=ffmpeg_path(),
        )
        frames = await count_frames(out)
        if frames != junction.d:
            raise RenderError(
                f"junção com {frames} quadros, esperado {junction.d}",
                code="render.frame_mismatch",
            )
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                out,
                "segment",
                source={"role": "junction", "segment_hash": digest},
                retention="until_published",
                delete_source=True,
                duration_s=junction.d / profile.fps,
                width=profile.width,
                height=profile.height,
            )
            render = await session.get(Render, render_id)
            if render is None:
                raise PermanentError("render.not_found", "render não existe")
            await _upsert_segment(
                session,
                project_id=project_id,
                render=render,
                kind="junction",
                scene_id=from_id,
                position=position,
                frame_count=junction.d,
                digest=digest,
                asset_id=asset.id,
            )
            await _mark_segments_done_if_complete(session, render)
            await session.commit()
            asset_id = asset.id
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
    return {"cached": False, "segment_hash": digest, "asset_id": str(asset_id)}
