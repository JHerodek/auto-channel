"""Coleta os fatos de conformidade de uma produção e calcula o relatório (F1-T22)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.domain.compliance import (
    SIMILAR_THRESHOLD,
    CheckStatus,
    ComplianceFacts,
    ComplianceReport,
    disclosed_first,
    evaluate,
    has_affiliate_link,
    is_non_commercial,
    mentions_link,
    script_similarity,
)
from autochannel.domain.errors import DomainError
from autochannel.pipeline.guardrails import rules_for_niche
from autochannel.pipeline.seo import script_credits
from autochannel.pipeline.seo_rules import validate_youtube_seo
from autochannel.settings.schemas import VideoSettings
from autochannel.settings.service import SettingsService

AI_SOURCES = frozenset({"ai_image", "ai_video"})
PUBLISHED_STATUSES = ("uploaded", "scheduled_remote", "private_unaudited")


async def latest_seo(
    session: AsyncSession, production_id: uuid.UUID, platform: str = "youtube"
) -> SeoMetadata | None:
    return await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == platform)
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )


async def _music_facts(
    session: AsyncSession, project_id: uuid.UUID, description: str, authors: list[str]
) -> dict[str, Any]:
    """Trilha escolhida nas Configurações de vídeo (asset `music`): licença e crédito."""
    video = VideoSettings.model_validate(
        (await SettingsService(session).resolve_for("video", project_id)).values
    )
    if not video.music_asset_id:
        return {}
    try:
        asset_id = uuid.UUID(video.music_asset_id)
    except ValueError:
        return {}
    asset = await session.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.project_id == project_id)
    )
    if asset is None:
        return {}
    source = asset.source or {}
    license_text = str(source.get("license", "")).strip()
    attribution = bool(source.get("attribution_required"))
    credit = str(source.get("author", "")).strip()
    return {
        "music_license": license_text,
        "music_non_commercial": is_non_commercial(license_text, bool(source.get("non_commercial"))),
        "music_attribution_required": attribution,
        "music_attribution_in_description": bool(credit) and credit in description,
    }


async def _has_ai_scene(session: AsyncSession, scenes: list[Scene]) -> bool:
    """Há cena cujo visual efetivo é gerado por IA: vale o asset em uso (`source.synthetic`), não só
    a origem pedida; cena de IA ainda sem asset conta como IA, pois vai gerar."""
    for scene in scenes:
        asset_id = scene.asset_override_id or scene.resolved_asset_id
        if asset_id is None:
            if scene.visual_source in AI_SOURCES:
                return True
            continue
        asset = await session.get(Asset, asset_id)
        if asset is not None and bool((asset.source or {}).get("synthetic")):
            return True
    return False


async def _narration(session: AsyncSession, script_id: uuid.UUID) -> str:
    rows = (
        (
            await session.execute(
                select(Scene.narration_text)
                .where(Scene.script_id == script_id)
                .order_by(Scene.position)
            )
        )
        .scalars()
        .all()
    )
    return " ".join(str(text) for text in rows)


async def _similar_to_previous(
    session: AsyncSession, production: Production, script: Script | None
) -> bool:
    """Compara com o roteiro de produções já publicadas do mesmo projeto."""
    if script is None:
        return False
    narration = await _narration(session, script.id)
    previous = (
        (
            await session.execute(
                select(Script)
                .join(Production, Production.id == Script.production_id)
                .where(
                    Script.project_id == production.project_id,
                    Production.status == "PUBLISHED",
                    Script.production_id != production.id,
                    Script.kind == "long",
                )
            )
        )
        .scalars()
        .all()
    )
    for other in previous:
        other_text = await _narration(session, other.id)
        if script_similarity(narration, other_text) > SIMILAR_THRESHOLD:
            return True
    return False


async def _mass_production(session: AsyncSession, project_id: uuid.UUID) -> bool:
    """5 ou mais produções distintas publicadas nas últimas 24 h (um vídeo em várias redes ou
    formatos é uma produção só; fila e falha não contam)."""
    since = utcnow() - timedelta(hours=24)
    count = await session.scalar(
        select(func.count(func.distinct(Publication.production_id))).where(
            Publication.project_id == project_id,
            Publication.created_at >= since,
            Publication.status.in_(PUBLISHED_STATUSES),
        )
    )
    return int(count or 0) >= 5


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
    music = await _music_facts(session, project.id, description, authors)
    links = (
        await session.execute(
            select(MonetizationLink.url, MonetizationLink.disclosure_text).where(
                MonetizationLink.project_id == project.id, MonetizationLink.is_active.is_(True)
            )
        )
    ).all()
    disclosures = [disclosure for _, disclosure in links]
    description_affiliate = (
        has_affiliate_link(description)
        or bool(extra.get("affiliate_block"))
        or mentions_link(description, [url for url, _ in links])
    )
    return ComplianceFacts(
        **music,
        similar_to_previous=await _similar_to_previous(session, production, script),
        stock_only=bool(scenes)
        and all(
            scene.visual_source == "stock" and scene.asset_override_id is None for scene in scenes
        ),
        mass_production=await _mass_production(session, project.id),
        affiliate_link=description_affiliate,
        affiliate_disclosed_first=disclosed_first(description, disclosures),
        has_ai_scene=await _has_ai_scene(session, scenes),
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
