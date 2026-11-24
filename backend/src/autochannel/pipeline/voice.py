"""Jobs de voz: `voice.synthesize` (narração por cena com cache) e `voice.align` (tempos).

Cache: a chave é o hash do texto da cena com provedor, voz, velocidade e tom. Cena já sintetizada
com a mesma chave reaproveita o asset e não chama o TTS de novo. Cada cena é gravada numa
transação própria, então um erro no meio não perde o que já foi feito.
"""

import hashlib
import shutil
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voice_profile import VoiceProfile
from autochannel.db.models.voiceover import Voiceover
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.tts.port import WordTiming
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage
from autochannel.usage.service import record_usage


def cache_key(text: str, provider: str, voice_id: str, rate: float, pitch: float) -> str:
    raw = "\x1f".join([text, provider, voice_id, f"{rate:.3f}", f"{pitch:.3f}"])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def timings_to_json(timings: list[WordTiming] | None) -> list[dict[str, Any]] | None:
    if timings is None:
        return None
    return [{"w": t.word, "start": t.start_s, "end": t.end_s} for t in timings]


async def _cached_asset(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, key: str
) -> Asset | None:
    async with factory() as session:
        return await session.scalar(
            select(Asset)
            .where(
                Asset.project_id == project_id,
                Asset.kind == "audio",
                Asset.source["cache_key"].as_string() == key,
            )
            .limit(1)
        )


@job_handler("voice.synthesize")
async def synthesize_voice(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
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
        kind = str(payload.get("kind", "long"))
        if kind not in ("long", "short"):
            raise PermanentError("voice.kind_invalid", "tipo de narração inválido")
        if kind == "short":
            # Short (F3-T01): narra o roteiro curto, com o áudio mestre da variante 9:16
            target_script_id = await session.scalar(
                select(Script.id)
                .where(Script.production_id == production_id, Script.kind == "short")
                .order_by(Script.version.desc())
                .limit(1)
            )
            if target_script_id is None:
                raise PermanentError("script.short_missing", "gere o roteiro do Short antes")
        else:
            if production.current_script_id is None:
                raise PermanentError("script.not_found", "gere o roteiro antes da narração")
            target_script_id = production.current_script_id
        profile = await session.scalar(
            select(VoiceProfile).where(
                VoiceProfile.project_id == project.id, VoiceProfile.is_default.is_(True)
            )
        )
        if profile is None:
            raise PermanentError("voice.no_profile", "escolha um perfil de voz padrão")
        scenes = (
            (
                await session.execute(
                    select(Scene)
                    .where(Scene.script_id == target_script_id)
                    .order_by(Scene.position)
                )
            )
            .scalars()
            .all()
        )
        if not scenes:
            raise PermanentError("scene.none", "o roteiro não tem cenas")
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).tts(project.id)
        if profile.provider != provider.name:
            raise PermanentError(
                "voice.provider_mismatch",
                f"o perfil usa '{profile.provider}' mas as Configurações usam '{provider.name}'",
            )
        plans = [(scene.id, scene.narration_text) for scene in scenes]
        script_id = target_script_id
        short_variant = kind == "short"
        project_id, timezone = project.id, project.timezone
        voice_id, rate, pitch, profile_id = (
            profile.voice_id,
            profile.rate,
            profile.pitch,
            profile.id,
        )

    # 2) por cena: cache ou síntese, depois ingestão e uso (uma transação por cena)
    factory = ctx.session_factory
    today = today_in(timezone)
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="voice-", dir=ctx.storage_root))
    entries: list[dict[str, Any]] = []
    keys: list[str] = []
    fresh = 0
    try:
        for index, (scene_id, text) in enumerate(plans):
            key = cache_key(text, provider.name, voice_id, rate, pitch)
            keys.append(key)
            cached = await _cached_asset(factory, project_id, key)
            if cached is not None:
                entries.append(
                    {
                        "scene_id": str(scene_id),
                        "asset_id": str(cached.id),
                        "duration_s": cached.duration_s,
                    }
                )
            else:
                result = await provider.synthesize(
                    text, voice_id=voice_id, rate=rate, pitch=pitch, out_dir=work_dir
                )
                async with factory() as session:
                    asset = await ingest(
                        session,
                        storage,
                        project_id,
                        result.audio_path,
                        "audio",
                        source={
                            "provider": provider.name,
                            "voice_id": voice_id,
                            "cache_key": key,
                            "word_timings": timings_to_json(result.word_timings),
                        },
                        retention="until_published",
                        delete_source=True,
                        duration_s=result.duration_s,
                    )
                    await record_usage(
                        session,
                        project_id=project_id,
                        provider=provider.name,
                        metric="tts_chars",
                        quantity=Decimal(len(text)),
                        cost_usd=Decimal("0"),
                        job_id=ctx.job_id,
                        occurred_on=today,
                    )
                    await session.commit()
                entries.append(
                    {
                        "scene_id": str(scene_id),
                        "asset_id": str(asset.id),
                        "duration_s": result.duration_s,
                    }
                )
                fresh += 1
            await ctx.progress((index + 1) / len(plans))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    # 3) narração da produção: uma linha por roteiro; o alinhamento vem no voice.align
    content_hash = hashlib.sha256("|".join(keys).encode("utf-8")).hexdigest()
    total_s = sum(float(entry["duration_s"] or 0.0) for entry in entries)
    total_chars = sum(len(text) for _, text in plans)
    now = utcnow()
    async with factory() as session:
        voiceover = await session.scalar(
            select(Voiceover).where(
                Voiceover.production_id == production_id, Voiceover.script_id == script_id
            )
        )
        if voiceover is None:
            voiceover = Voiceover(
                project_id=project_id,
                production_id=production_id,
                script_id=script_id,
                created_at=now,
            )
            session.add(voiceover)
        voiceover.voice_profile_id = profile_id
        voiceover.provider = provider.name
        voiceover.scene_audio = entries
        if voiceover.content_hash != content_hash:
            # Só zera os tempos quando a narração mudou: o `voice.align` é idempotente por hash,
            # então regenerar sem mudança não o enfileira de novo e perderia os tempos.
            voiceover.word_timings = []
        voiceover.duration_s = total_s
        voiceover.characters = total_chars
        voiceover.content_hash = content_hash
        voiceover.updated_at = now
        await session.flush()
        if short_variant:
            # o Short alinha as palavras (legendas 9:16) e só depois vai ao mestre 9:16
            await enqueue(
                session,
                "voice.align",
                {"production_id": str(production_id), "kind": "short"},
                now=now,
                project_id=project_id,
                idempotency_key=f"voice.align:short:{production_id}:{content_hash}",
            )
        else:
            await enqueue(
                session,
                "voice.align",
                {"production_id": str(production_id)},
                now=now,
                project_id=project_id,
                idempotency_key=f"voice.align:{production_id}:{content_hash}",
            )
        await session.commit()

    return {"scenes": len(plans), "synthesized": fresh, "cached": len(plans) - fresh}


def _native_timings(source: dict[str, Any] | None) -> list[WordTiming] | None:
    raw = (source or {}).get("word_timings")
    if raw is None:
        return None
    return [WordTiming(str(w["w"]), float(w["start"]), float(w["end"])) for w in raw]


async def _align_script_id(
    session: AsyncSession, production_id: uuid.UUID, is_short: bool
) -> uuid.UUID | None:
    if is_short:
        return await session.scalar(
            select(Script.id)
            .where(Script.production_id == production_id, Script.kind == "short")
            .order_by(Script.version.desc())
            .limit(1)
        )
    production = await session.get(Production, production_id)
    return production.current_script_id if production is not None else None


@job_handler("voice.align")
async def align_voice(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Tempos por palavra de cada cena, em tempo local à cena (o absoluto vem do áudio mestre).

    Usa os tempos nativos do TTS quando a contagem de palavras bate; senão alinha com o
    `AlignmentProvider` (faster-whisper ou fake) sobre o áudio da cena.
    """
    production_id = uuid.UUID(str(payload["production_id"]))
    is_short = str(payload.get("kind", "long")) == "short"
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura (o longo e o Short têm uma narração cada: escolhe pelo roteiro)
    async with ctx.session_factory() as session:
        script_id = await _align_script_id(session, production_id, is_short)
        voiceover = await session.scalar(
            select(Voiceover).where(
                Voiceover.production_id == production_id, Voiceover.script_id == script_id
            )
        )
        if voiceover is None:
            raise PermanentError("voiceover.not_found", "gere a narração antes do alinhamento")
        project = await session.get(Project, voiceover.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        plan: list[tuple[uuid.UUID, str, str, list[WordTiming] | None]] = []
        for entry in voiceover.scene_audio:
            scene_id = uuid.UUID(str(entry["scene_id"]))
            scene = await session.get(Scene, scene_id)
            asset = await session.get(Asset, uuid.UUID(str(entry["asset_id"])))
            if scene is None or asset is None:
                raise PermanentError("voice.stale", "a narração não corresponde mais às cenas")
            plan.append(
                (scene_id, scene.narration_text, asset.storage_key, _native_timings(asset.source))
            )
        kek = ctx.kek or kek_from_env("")
        aligner = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).aligner(project.id)
        language, voiceover_id, content_hash = (
            project.language,
            voiceover.id,
            voiceover.content_hash,
        )

    # 2) por cena: tempos nativos quando batem com o texto, senão alinhamento
    word_timings: list[dict[str, Any]] = []
    aligned_by_model = 0
    for scene_id, text, storage_key, native in plan:
        words = text.split()
        timings = native if native is not None and len(native) == len(words) else None
        if timings is None:
            timings = await aligner.align(storage.local_path(storage_key), text, language=language)
            aligned_by_model += 1
        if len(timings) != len(words):
            raise PermanentError(
                "voice.align_mismatch",
                f"cena {scene_id}: {len(timings)} tempos para {len(words)} palavras",
            )
        word_timings.extend(
            {"w": word, "start": t.start_s, "end": t.end_s, "scene": str(scene_id)}
            for word, t in zip(words, timings, strict=True)
        )

    # 3) grava só se a narração não mudou durante o alinhamento
    async with ctx.session_factory() as session:
        current = await session.get(Voiceover, voiceover_id)
        if current is None or current.content_hash != content_hash:
            return {"stale": True, "words": 0}
        current.word_timings = word_timings
        current.updated_at = utcnow()
        if is_short:
            await enqueue(
                session,
                "audio.master",
                {"production_id": str(production_id), "variant": "short_9x16"},
                now=utcnow(),
                project_id=current.project_id,
                idempotency_key=f"audio.master:short:{production_id}:{content_hash}",
            )
        else:
            await enqueue(
                session,
                "storyboard.build",
                {"production_id": str(production_id)},
                now=utcnow(),
                project_id=current.project_id,
            )
        await session.commit()
    return {"stale": False, "words": len(word_timings), "aligned_by_model": aligned_by_model}
