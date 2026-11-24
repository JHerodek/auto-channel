"""Coleta os fatos de conformidade de uma produção e calcula o relatório (F1-T22)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.domain.compliance import CheckStatus, ComplianceFacts, ComplianceReport, evaluate
from autochannel.domain.errors import DomainError
from autochannel.pipeline.guardrails import rules_for_niche
from autochannel.pipeline.seo import script_credits
from autochannel.pipeline.seo_rules import validate_youtube_seo

AI_SOURCES = frozenset({"ai_image", "ai_video"})


async def latest_seo(
    session: AsyncSession, production_id: uuid.UUID, platform: str = "youtube"
) -> SeoMetadata | None:
    return await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == platform)
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )


async def collect_facts(
    session: AsyncSession, production: Production, project: Project
) -> ComplianceFacts:
    script = (
        await session.get(Script, production.current_script_id)
        if production.current_script_id
        else None
    )
    scenes = []
    if script is not None:
        scenes = list(
            (await session.execute(select(Scene).where(Scene.script_id == script.id))).scalars()
        )
    seo = await latest_seo(session, production.id)
    extra = (seo.extra if seo else None) or {}
    disclaimer = str(script.content.get("disclaimer", "")).strip() if script else ""
    description = seo.description if seo else ""
    credits = await script_credits(session, script.id) if script else []
    authors = [author for author, _ in credits if author]
    return ComplianceFacts(
        has_ai_scene=any(scene.visual_source in AI_SOURCES for scene in scenes),
        synthetic_content=bool(seo and seo.synthetic_content),
        uses_synthetic_voice=True,  # a narração é TTS neste produto
        synthetic_reviewed=bool(extra.get("synthetic_reviewed")),
        kids_answered=bool(extra.get("kids_reviewed")),
        made_for_kids=bool(seo and seo.made_for_kids),
        niche_requires_disclaimer=bool(rules_for_niche(project.niche)),
        disclaimer_in_description=bool(disclaimer) and disclaimer in description,
        has_attribution_assets=bool(credits),
        attribution_in_description=all(author in description for author in authors),
        guardrail_severity=str(
            ((script.guardrail_report if script else None) or {}).get("severity", "none")
        ),
        seo_problems=(
            validate_youtube_seo(seo.title, seo.description, seo.tags, seo.hashtags) if seo else []
        ),
    )


async def compliance_report(
    session: AsyncSession, production: Production, project: Project
) -> ComplianceReport:
    return evaluate(await collect_facts(session, production, project))


def blocking_error(report: ComplianceReport) -> DomainError:
    return DomainError(
        code="compliance.blocking",
        title="A publicação está bloqueada pela conformidade",
        status=409,
        detail="Resolva os itens marcados antes de agendar ou exportar.",
        errors=[
            {"field": item.code, "message": item.message}
            for item in report.items
            if item.status is CheckStatus.FAIL
        ],
    )
