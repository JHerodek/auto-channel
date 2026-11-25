"""Job `script.generate`: gera um roteiro versionado, valida e leva a produção a SCRIPT_REVIEW.

Fases: (1) leitura numa sessão curta; (2) chamada ao provedor, fora de transação, com uma nova
tentativa se a validação de domínio reprovar; (3) escrita: nova versão do roteiro (imutável),
cenas com hash, ponteiro `current_script_id`, transição `script_ready` e o job de guardrails.
"""

import hashlib
import json
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.idea import Idea
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline import productions as production_service
from autochannel.pipeline.llm_calls import call_llm
from autochannel.pipeline.script_schema import (
    short_word_budget,
    validate_script,
    validate_short,
    word_budget,
)
from autochannel.providers.llm.port import LLMResult
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import ScriptOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

DEFAULT_TARGET_S = 480.0  # 8 minutos, alvo padrão de vídeo longo
DEFAULT_SHORT_TARGET_S = 45.0  # Short: entre 20 e 55 s
MAX_ATTEMPTS = 2  # validação de domínio: 1 tentativa + 1 correção com os erros


def scene_hash(section: str, narration: str, caption: str, query: str, seconds: float) -> str:
    """Hash dos campos que afetam o render (ARQUITETURA §5): muda só se algum muda."""
    payload = json.dumps(
        [section, narration, caption, query, seconds], ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def scene_content_hash(scene: Any, asset_sha: str | None = None) -> str:
    """Hash da cena já com a origem do visual (F3-T25): prompt de vídeo, origem e provedor entram,
    senão trocar de stock para IA, ou de provedor, reaproveitaria a chave de um job antigo.
    Cena de stock comum mantém o hash base (o cache de render não muda).
    """
    base = scene_hash(
        scene.section,
        scene.narration_text,
        scene.caption_text,
        scene.visual_query_en,
        scene.target_duration_s,
    )
    visual = [scene.visual_source, scene.video_prompt or "", scene.video_gen_provider or ""]
    if visual != ["stock", "", ""]:
        base = hashlib.sha256(json.dumps([base, visual], ensure_ascii=False).encode()).hexdigest()
    return hashlib.sha256(f"{base}|{asset_sha}".encode()).hexdigest() if asset_sha else base


async def _next_version(session: AsyncSession, production_id: uuid.UUID, kind: str) -> int:
    current = await session.scalar(
        select(func.max(Script.version)).where(
            Script.production_id == production_id, Script.kind == kind
        )
    )
    return int(current or 0) + 1


async def auto_ai_sections(session: AsyncSession, project_id: uuid.UUID) -> frozenset[str]:
    """Seções com vídeo por IA (`video_gen.auto_scenes`), só com o módulo ligado (F3-T27)."""
    values = (await SettingsService(session).resolve_for("video_gen", project_id)).values
    if not values.get("enabled"):
        return frozenset()
    return frozenset(str(item) for item in values.get("auto_scenes", []))


def visual_source_for(section: str, ai_sections: frozenset[str]) -> str:
    """Origem inicial da cena: vídeo por IA para as seções escolhidas, senão stock (F3-T27)."""
    return "ai_video" if section in ai_sections else "stock"


async def persist_version(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    content: ScriptOut,
    model: str,
    prompt_template_id: uuid.UUID | None,
    prompt_version: int | None,
    tokens_in: int,
    tokens_out: int,
    kind: str = "long",
    parent_script_id: uuid.UUID | None = None,
) -> Script:
    """Grava uma nova versão imutável do roteiro, com as cenas.

    Roteiro longo aponta `current_script_id`; ao regenerá-lo, os Shorts existentes ficam
    marcados como `stale` (não são apagados).
    """
    now = utcnow()
    version = await _next_version(session, production_id, kind)
    script = Script(
        project_id=project_id,
        production_id=production_id,
        version=version,
        kind=kind,
        parent_script_id=parent_script_id,
        content={
            "hook": content.hook,
            "summary": content.summary,
            "cta": content.cta,
            "disclaimer": content.disclaimer,
        },
        model=model,
        prompt_template_id=prompt_template_id,
        prompt_version=prompt_version,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        created_at=now,
        updated_at=now,
    )
    session.add(script)
    await session.flush()
    if kind == "long":
        await _mark_shorts_stale(session, production_id)
    ai_sections = await auto_ai_sections(session, project_id)
    for position, scene in enumerate(content.scenes):
        source = visual_source_for(scene.section, ai_sections)
        session.add(
            Scene(
                project_id=project_id,
                script_id=script.id,
                position=position,
                section=scene.section,
                narration_text=scene.narration_text,
                caption_text=scene.caption_text,
                visual_source=source,
                video_prompt=scene.visual_query_en if source == "ai_video" else "",
                visual_query_en=scene.visual_query_en,
                target_duration_s=scene.target_duration_s,
                content_hash=scene_hash(
                    scene.section,
                    scene.narration_text,
                    scene.caption_text,
                    scene.visual_query_en,
                    scene.target_duration_s,
                ),
                created_at=now,
                updated_at=now,
            )
        )
    if kind == "long":
        production = await session.get(Production, production_id)
        if production is not None:
            production.current_script_id = script.id
    return script


async def _mark_shorts_stale(session: AsyncSession, production_id: uuid.UUID) -> None:
    shorts = (
        (
            await session.execute(
                select(Script).where(Script.production_id == production_id, Script.kind == "short")
            )
        )
        .scalars()
        .all()
    )
    for short in shorts:
        short.content = {**short.content, "stale": True}


async def _generate_valid(
    ctx: JobContext,
    rate_key: str,
    provider: Any,
    system: str,
    user: str,
    validate: Callable[[ScriptOut], None],
    temperature: float,
) -> LLMResult[ScriptOut]:
    prompt = user
    for attempt in range(MAX_ATTEMPTS):
        result = await call_llm(
            ctx,
            rate_key,
            provider.generate_structured(
                system=system, user=prompt, schema=ScriptOut, temperature=temperature
            ),
        )
        try:
            validate(result.parsed)
            return result
        except DomainError as error:
            if attempt + 1 >= MAX_ATTEMPTS:
                raise PermanentError("script.invalid", str(error.errors)) from error
            problems = "; ".join(item["message"] for item in error.errors)
            prompt = (
                f"{user}\n\nSua resposta anterior foi reprovada: {problems}. "
                "Corrija e responda só o JSON válido."
            )
    raise PermanentError("script.invalid", "sem resposta válida")  # pragma: no cover


async def _short_context(session: AsyncSession, production: Production) -> dict[str, Any]:
    """Trechos do roteiro longo atual que alimentam o prompt do Short (sem reescrever tudo)."""
    if production.current_script_id is None:
        raise PermanentError("script.long_missing", "gere o roteiro longo antes do Short")
    long_script = await session.get(Script, production.current_script_id)
    if long_script is None:
        raise PermanentError("script.long_missing", "roteiro longo não existe")
    scenes = (
        (
            await session.execute(
                select(Scene).where(Scene.script_id == long_script.id).order_by(Scene.position)
            )
        )
        .scalars()
        .all()
    )
    titles = "; ".join(f"{scene.section}: {scene.narration_text[:60]}" for scene in scenes)
    return {
        "parent_script_id": long_script.id,
        "script_hook": str(long_script.content.get("hook", "")),
        "script_summary": str(long_script.content.get("summary", "")),
        "scene_titles": titles,
    }


@job_handler("script.generate")
async def generate_script(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    feedback = payload.get("feedback")
    kind = str(payload.get("kind", "long"))
    if kind not in ("long", "short"):
        raise PermanentError("script.kind_invalid", "tipo de roteiro inválido")
    is_short = kind == "short"

    # 0) início: IDEA_APPROVED -> SCRIPTING antes de qualquer trabalho que possa falhar, para que
    # uma falha definitiva do job (aplicada como `fail` pelo worker) encontre a produção em
    # SCRIPTING. Em nova tentativa ou regeneração a produção já está em SCRIPTING. O Short não
    # muda o estado da produção: ele nasce depois do roteiro longo.
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        if production.status == "IDEA_APPROVED" and not is_short:
            await production_service.apply_event(
                session,
                project_id=production.project_id,
                production_id=production_id,
                event="start_script",
                now=utcnow(),
                actor_type="system",
            )
            await session.commit()

    # 1) leitura
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        idea = await session.get(Idea, production.idea_id) if production.idea_id else None
        resolved = await SettingsService(session).resolve_for("ai", project.id)
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).llm(project.id)
        topic = idea.title if idea is not None else production.working_title
        if idea is not None and idea.angle:
            topic = f"{idea.title} — {idea.angle}"
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "niche": project.niche or "",
            "audience": project.audience or "",
            "tone_of_voice": project.tone_of_voice or "",
            "topic": topic,
            "guidelines": "",  # brand kit entra na F1-T20
            "forbidden_claims": "",
        }
        parent_script_id: uuid.UUID | None = None
        if is_short:
            short_ctx = await _short_context(session, production)
            parent_script_id = short_ctx.pop("parent_script_id")
            target_s = float(payload.get("target_s") or DEFAULT_SHORT_TARGET_S)
            variables.update(short_ctx)
            variables["short_word_budget"] = short_word_budget(target_s)
            template = await get_active_template(session, "script_short", project.id)

            def validate(script: ScriptOut) -> None:
                validate_short(script)
        else:
            template = await get_active_template(session, "script_long", project.id)
            target_s = float(production.target_duration_s or DEFAULT_TARGET_S)
            variables["target_minutes"] = round(target_s / 60, 1)
            variables["word_budget"] = word_budget(target_s)

            def validate(script: ScriptOut) -> None:
                validate_script(script, target_s)

        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        if feedback:
            user += f"\n\nAjuste pedido pelo usuário: {feedback}"
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        template_id, template_version = template.id, template.version
        timezone = project.timezone
        project_id = project.id

    # 2) chamada ao provedor (fora de transação)
    result = await _generate_valid(ctx, rate_key, provider, system, user, validate, temperature)
    script_out = result.parsed
    used = getattr(provider, "last_used", None) or provider.name

    # 3) escrita
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção sumiu durante a geração")
        script = await persist_version(
            session,
            project_id=project_id,
            production_id=production_id,
            content=script_out,
            model=result.model,
            prompt_template_id=template_id,
            prompt_version=template_version,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            kind=kind,
            parent_script_id=parent_script_id,
        )
        version = script.version
        await record_llm_usage(session, project_id, used, result, ctx.job_id, today_in(timezone))
        if not is_short:
            await production_service.apply_event(
                session,
                project_id=project_id,
                production_id=production_id,
                event="script_ready",
                now=utcnow(),
            )
        await enqueue(
            session,
            "script.guardrails",
            {"script_id": str(script.id)},
            now=utcnow(),
            project_id=project_id,
            idempotency_key=f"guardrails:{script.id}",
        )
        await session.commit()
    if ctx.event_bus is not None and not is_short:
        ctx.event_bus.publish(
            "production.updated",
            {"production_id": str(production_id), "status": "SCRIPT_REVIEW"},
            project_id=project_id,
        )
    return {
        "script_id": str(script.id),
        "kind": kind,
        "version": version,
        "scenes": len(script_out.scenes),
    }
