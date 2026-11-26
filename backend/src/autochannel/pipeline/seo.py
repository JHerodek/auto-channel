"""Job `seo.generate`: metadados do YouTube com validação de limites e uma nova tentativa.

Capítulos só existem quando o chamador passa as fronteiras das seções (`sections`, vindas do
áudio mestre na F1-T16). Sem elas, a descrição sai sem capítulos, e isso é intencional.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.llm_calls import call_llm
from autochannel.pipeline.seo_chapters import build_chapters
from autochannel.pipeline.seo_rules import CAPTION_LIMITS, CAPTION_PLATFORMS, validate_seo
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import CaptionOut, SeoOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.schemas import VideoSettings
from autochannel.settings.service import SettingsService

MAX_ATTEMPTS = 2
PLATFORM = "youtube"


PROVIDER_LABELS = {"pexels": "Pexels"}


def build_attribution_block(credits: list[tuple[str, str]], music_credit: str = "") -> str:
    """Créditos de stock: `(autor, provedor)` → "Vídeos: A, B (Pexels)", sem repetir autor.
    O crédito da trilha, se houver, vem em "Música: ..."."""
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
    if music_credit.strip():
        lines.append(f"Música: {music_credit.strip()}")
    return "\n".join(lines)


async def music_credit(session: AsyncSession, project_id: uuid.UUID) -> str:
    """Crédito da trilha escolhida nas Configurações de vídeo (autor e licença), quando a licença
    exige atribuição. Vazio se não há trilha ou o crédito não é exigido."""
    video = VideoSettings.model_validate(
        (await SettingsService(session).resolve_for("video", project_id)).values
    )
    if not video.music_asset_id:
        return ""
    asset = await session.get(Asset, uuid.UUID(video.music_asset_id))
    source = (asset.source if asset is not None else None) or {}
    author = str(source.get("author", "")).strip()
    if not (author and source.get("attribution_required")):
        return ""
    license_text = str(source.get("license", "")).strip()
    return f"{author} ({license_text})" if license_text else author


def split_affiliate_block(links: list[tuple[str, str, str]]) -> tuple[str, str]:
    """Avisos de divulgação (vão antes da introdução) e a lista de links (depois dela)."""
    usable = [
        (name.strip(), url.strip(), disclosure.strip())
        for name, url, disclosure in links
        if disclosure.strip() and url.strip().startswith(("http://", "https://"))
    ]
    if not usable:
        return "", ""
    disclosures = list(dict.fromkeys(disclosure for _, _, disclosure in usable))
    lines = [f"{name}: {url}" for name, url, _ in usable]
    return "\n".join(disclosures), "\n".join(["Links de afiliado:", *lines])


def build_affiliate_block(links: list[tuple[str, str, str]]) -> str:
    """Links de afiliado ativos: `(nome, url, disclosure_text)`. Sem aviso ou URL http(s), o link
    não entra (F4-T07): o aviso de divulgação é obrigatório para qualquer link de afiliado."""
    usable = [
        (name.strip(), url.strip(), disclosure.strip())
        for name, url, disclosure in links
        if disclosure.strip() and url.strip().startswith(("http://", "https://"))
    ]
    if not usable:
        return ""
    disclosures = list(dict.fromkeys(disclosure for _, _, disclosure in usable))
    lines = [f"{name}: {url}" for name, url, _ in usable]
    return "\n".join([*disclosures, "Links de afiliado:", *lines])


def assemble_description(
    intro: str,
    sections: list[tuple[float, str]],
    total_s: float | None,
    disclaimer: str,
    hashtags: list[str],
    attribution: str = "",
    affiliate: str = "",
    affiliate_disclosure: str = "",
) -> str:
    chapters = build_chapters(sections, total_s) if sections else ""
    # O aviso de divulgação de afiliado abre a descrição, antes da introdução (parte visível antes
    # da dobra); os links ficam depois dela.
    parts = [
        affiliate_disclosure.strip(),
        intro.strip(),
        affiliate,
        chapters,
        disclaimer.strip(),
        attribution,
        " ".join(hashtags),
    ]
    return "\n\n".join(part for part in parts if part)


AI_NOTICES = {
    "pt": "Conteúdo criado com ajuda de IA.",
    "en": "Created with the help of AI.",
    "es": "Contenido creado con ayuda de IA.",
}


def ai_notice(language: str) -> str:
    """Aviso de conteúdo gerado por IA no idioma do projeto (padrão: português)."""
    return AI_NOTICES.get(language.split("-", 1)[0].lower(), AI_NOTICES["pt"])


def with_ai_notice(caption: str, synthetic: bool, language: str) -> str:
    """Acrescenta o aviso de IA ao fim da legenda quando o conteúdo é sintético (F5-T16).

    O campo nativo de divulgação de cada rede não foi conferido (F5-T26); até lá o aviso vai como
    texto, o que vale em qualquer rede. Idempotente: não repete um aviso que já está na legenda.
    """
    notice = ai_notice(language)
    if not synthetic or notice in caption:
        return caption
    return f"{caption.rstrip()}\n\n{notice}" if caption.strip() else notice


def assemble_caption(
    caption: str,
    hashtags: list[str],
    *,
    max_chars: int,
    disclaimer: str = "",
    attribution: str = "",
    affiliate_disclosure: str = "",
) -> str:
    """Legenda das redes sem YouTube: texto, aviso do nicho, atribuição e hashtags (F5-T16).

    Os blocos obrigatórios (divulgação de afiliado, aviso do nicho, atribuição) nunca são
    cortados: se não couberem, a validação de tamanho recusa. As hashtags são o que sobra de
    espaço e saem primeiro. Hashtag que o modelo já escreveu no texto não se repete.
    """
    base = "\n\n".join(
        part
        for part in (
            affiliate_disclosure.strip(),
            caption.strip(),
            disclaimer.strip(),
            attribution,
        )
        if part
    )
    lowered = base.lower()
    missing = [tag for tag in hashtags if tag.lower() not in lowered]
    line = " ".join(missing)
    if not line:
        return base
    joined = f"{base}\n\n{line}" if base else line
    return joined if len(joined) <= max_chars else base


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


@dataclass(frozen=True)
class _Draft:
    title: str
    description: str
    tags: list[str]
    hashtags: list[str]
    category: str


def _build_draft(
    platform: str,
    out: Any,
    sections: list[tuple[float, str]],
    total_s: float | None,
    disclaimer: str,
    credits: list[tuple[str, str]],
    affiliate: str = "",
    affiliate_disclosure: str = "",
    music: str = "",
) -> _Draft:
    """YouTube: título, descrição com capítulos e tags. Outras redes: só a legenda."""
    if platform == PLATFORM:
        description = assemble_description(
            out.description_intro,
            sections,
            total_s,
            disclaimer,
            out.hashtags,
            build_attribution_block(credits, music),
            affiliate,
            affiliate_disclosure,
        )
        return _Draft(out.title, description, list(out.tags), list(out.hashtags), out.category_hint)
    caption = str(out.caption).strip()
    first_line = caption.splitlines()[0][:80] if caption else ""
    limits = CAPTION_LIMITS.get(platform)
    full = assemble_caption(
        caption,
        list(out.hashtags),
        max_chars=limits.max_caption_chars if limits else 2200,
        disclaimer=disclaimer,
        attribution=build_attribution_block(credits, music),
        affiliate_disclosure=affiliate_disclosure,
    )
    return _Draft(first_line, full, [], list(out.hashtags), "")


async def _compliance_answers(
    session: AsyncSession, production_id: uuid.UUID
) -> SeoMetadata | None:
    """Última versão do YouTube, onde ficam as respostas de conformidade (F1-T22)."""
    return await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == PLATFORM)
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )


@job_handler("seo.generate")
async def generate_seo(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    platform = str(payload.get("platform") or PLATFORM)
    if platform != PLATFORM and platform not in CAPTION_PLATFORMS:
        raise PermanentError("seo.platform", f"plataforma sem SEO: {platform}")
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
        template = await get_active_template(session, f"seo_{platform}", project.id)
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
        active_links = await session.scalars(
            select(MonetizationLink).where(
                MonetizationLink.project_id == project.id,
                MonetizationLink.is_active.is_(True),
            )
        )
        affiliate_disclosure, affiliate = split_affiliate_block(
            [(link.name, link.url, link.disclosure_text) for link in active_links]
        )
        music = await music_credit(session, project.id)
        # Conformidade já respondida no YouTube: as outras redes herdam, sem perguntar de novo.
        answers = await _compliance_answers(session, production_id)
        answer_flags = (
            bool(answers and answers.synthetic_content),
            bool(answers and answers.made_for_kids),
            {
                key: value
                for key, value in ((answers.extra if answers else None) or {}).items()
                if key in ("synthetic_reviewed", "kids_reviewed")
            },
        )
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        language, timezone, project_id = project.language, project.timezone, project.id

    # 2) chamada ao provedor, com uma nova tentativa se algum limite estourar
    schema_cls: type[BaseModel] = SeoOut if platform == PLATFORM else CaptionOut
    prompt = user
    result = None
    draft = _Draft(title="", description="", tags=[], hashtags=[], category="")
    problems: list[str] = []
    for _attempt in range(MAX_ATTEMPTS):
        result = await call_llm(
            ctx,
            rate_key,
            provider.generate_structured(
                system=system, user=prompt, schema=schema_cls, temperature=temperature
            ),
        )
        draft = _build_draft(
            platform,
            result.parsed,
            sections,
            total_s,
            disclaimer,
            credits,
            affiliate,
            affiliate_disclosure,
            music,
        )
        problems = validate_seo(
            platform,
            title=draft.title,
            description=draft.description,
            tags=draft.tags,
            hashtags=draft.hashtags,
        )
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
    used = getattr(provider, "last_used", None) or provider.name

    # 3) escrita: nova versão (imutável)
    async with ctx.session_factory() as session:
        current = await session.scalar(
            select(func.max(SeoMetadata.version)).where(
                SeoMetadata.production_id == production_id, SeoMetadata.platform == platform
            )
        )
        version = int(current or 0) + 1
        now = utcnow()
        synthetic, made_for_kids, extra = answer_flags
        session.add(
            SeoMetadata(
                project_id=project_id,
                production_id=production_id,
                platform=platform,
                version=version,
                title=draft.title,
                description=draft.description,
                tags=list(draft.tags),
                hashtags=list(draft.hashtags),
                category=draft.category,
                language=language,
                made_for_kids=made_for_kids,
                synthetic_content=synthetic,
                affiliate_block=bool(affiliate),
                extra=extra,
                created_at=now,
                updated_at=now,
            )
        )
        await record_llm_usage(session, project_id, used, result, ctx.job_id, today_in(timezone))
        await session.commit()
    return {"version": version, "platform": platform, "title_chars": len(draft.title)}
