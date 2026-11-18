"""Job `seo.generate`: metadados do YouTube com validação de limites e uma nova tentativa.

Capítulos só existem quando o chamador passa as fronteiras das seções (`sections`, vindas do
áudio mestre na F1-T16). Sem elas, a descrição sai sem capítulos, e isso é intencional.
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.llm_calls import call_llm
from autochannel.pipeline.seo_chapters import build_chapters
from autochannel.pipeline.seo_rules import validate_youtube_seo
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import SeoOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService

MAX_ATTEMPTS = 2
PLATFORM = "youtube"


PROVIDER_LABELS = {"pexels": "Pexels"}


def build_attribution_block(credits: list[tuple[str, str]]) -> str:
    """Créditos de stock: `(autor, provedor)` → "Vídeos: A, B (Pexels)", sem repetir autor."""
    by_provider: dict[str, list[str]] = {}
    for author, provider in credits:
        names = by_provider.setdefault(provider, [])
        if author and author not in names:
            names.append(author)
    lines = [
        f"Vídeos: {', '.join(names)} ({PROVIDER_LABELS.get(provider, provider.title())})"
        for provider, names in by_provider.items()
        if names
    ]
    return "\n".join(lines)


def assemble_description(
    intro: str,
    sections: list[tuple[float, str]],
    total_s: float | None,
    disclaimer: str,
    hashtags: list[str],
    attribution: str = "",
) -> str:
    chapters = build_chapters(sections, total_s) if sections else ""
    parts = [intro.strip(), chapters, disclaimer.strip(), attribution, " ".join(hashtags)]
    return "\n\n".join(part for part in parts if part)


async def script_credits(session: AsyncSession, script_id: uuid.UUID) -> list[tuple[str, str]]:
    """Créditos dos assets de stock usados pelas cenas do roteiro que exigem atribuição."""
    rows = await session.execute(
        select(Asset.source)
        .join(Scene, Scene.resolved_asset_id == Asset.id)
        .where(Scene.script_id == script_id)
    )
    credits: list[tuple[str, str]] = []
    for (source,) in rows.all():
        data = source or {}
        if data.get("attribution_required"):
            credits.append((str(data.get("author", "")), str(data.get("provider", ""))))
    return credits


@job_handler("seo.generate")
async def generate_seo(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    sections = [(float(start), str(title)) for start, title in payload.get("sections") or []]
    total_s = payload.get("total_s")

    # 1) leitura
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        script = (
            await session.get(Script, production.current_script_id)
            if production.current_script_id
            else None
        )
        if script is None:
            raise PermanentError("script.not_found", "gere o roteiro antes do SEO")
        template = await get_active_template(session, "seo_youtube", project.id)
        resolved = await SettingsService(session).resolve_for("ai", project.id)
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).llm(project.id)
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "niche": project.niche or "",
            "script_summary": str(script.content.get("summary", "")),
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        disclaimer = str(script.content.get("disclaimer", ""))
        credits = await script_credits(session, script.id)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        language, timezone, project_id = project.language, project.timezone, project.id

    # 2) chamada ao provedor, com uma nova tentativa se algum limite estourar
    prompt = user
    result = None
    description = ""
    problems: list[str] = []
    for _attempt in range(MAX_ATTEMPTS):
        result = await call_llm(
            ctx,
            rate_key,
            provider.generate_structured(
                system=system, user=prompt, schema=SeoOut, temperature=temperature
            ),
        )
        out = result.parsed
        description = assemble_description(
            out.description_intro,
            sections,
            total_s,
            disclaimer,
            out.hashtags,
            build_attribution_block(credits),
        )
        problems = validate_youtube_seo(out.title, description, out.tags, out.hashtags)
        if not problems:
            break
        prompt = (
            f"{user}\n\nSua resposta anterior excedeu limites: {', '.join(problems)}. "
            "Corrija e responda só o JSON válido."
        )
    if problems:
        raise PermanentError("seo.invalid", ", ".join(problems))
    if result is None:  # o laço roda ao menos uma vez; isto não acontece
        raise PermanentError("seo.invalid", "sem resposta do provedor")
    out = result.parsed
    used = getattr(provider, "last_used", None) or provider.name

    # 3) escrita: nova versão (imutável)
    async with ctx.session_factory() as session:
        current = await session.scalar(
            select(func.max(SeoMetadata.version)).where(
                SeoMetadata.production_id == production_id, SeoMetadata.platform == PLATFORM
            )
        )
        version = int(current or 0) + 1
        now = utcnow()
        session.add(
            SeoMetadata(
                project_id=project_id,
                production_id=production_id,
                platform=PLATFORM,
                version=version,
                title=out.title,
                description=description,
                tags=list(out.tags),
                hashtags=list(out.hashtags),
                category=out.category_hint,
                language=language,
                made_for_kids=False,
                synthetic_content=False,
                affiliate_block=False,
                created_at=now,
                updated_at=now,
            )
        )
        await record_llm_usage(session, project_id, used, result, ctx.job_id, today_in(timezone))
        await session.commit()
    return {"version": version, "title_chars": len(out.title)}
