"""Job `thumbnail.generate`: textos pelo LLM, quadro-base, 3 variantes renderizadas e registradas.

A variante 0 fica selecionada. Rodar de novo substitui as variantes da produção (os assets antigos
continuam no storage e somem pela retenção).
"""

import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import delete, select

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.pipeline.llm_calls import call_llm
from autochannel.providers.llm.port import LLMProvider, LLMResult
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import ThumbnailTextOut
from autochannel.providers.llm.usage import record_llm_usage
from autochannel.providers.registry import ProviderRegistry, provider_rate_key
from autochannel.render.ffmpeg.frames import extract_frame
from autochannel.render.thumbnails.render import LAYOUTS, render_thumbnail
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

MAX_WORDS = 4
MAX_ATTEMPTS = 2


def _valid(variants: list[str]) -> str | None:
    too_long = [v for v in variants if len(v.split()) > MAX_WORDS]
    return f"textos com mais de {MAX_WORDS} palavras: {too_long}" if too_long else None


async def _texts(
    ctx: JobContext,
    provider: LLMProvider,
    rate_key: str,
    system: str,
    user: str,
    temperature: float,
) -> tuple[ThumbnailTextOut, LLMResult[ThumbnailTextOut]]:
    prompt = user
    for _attempt in range(MAX_ATTEMPTS):
        result = await call_llm(
            ctx,
            rate_key,
            provider.generate_structured(
                system=system, user=prompt, schema=ThumbnailTextOut, temperature=temperature
            ),
        )
        problem = _valid(result.parsed.variants)
        if problem is None:
            return result.parsed, result
        prompt = (
            f"{user}\n\nSua resposta anterior foi reprovada: {problem}. "
            "Corrija e responda só o JSON."
        )
    raise PermanentError("thumbnail.invalid_text", "textos fora do limite de palavras")


@job_handler("thumbnail.generate")
async def generate_thumbnails(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    # 1) leitura
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None or production.current_script_id is None:
            raise PermanentError("production.not_ready", "a produção precisa de roteiro")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        hook = await session.scalar(
            select(Scene).where(
                Scene.script_id == production.current_script_id, Scene.position == 0
            )
        )
        if hook is None or hook.resolved_asset_id is None:
            raise PermanentError("thumbnail.no_base", "a cena de abertura ainda não tem vídeo")
        base_asset = await session.get(Asset, hook.resolved_asset_id)
        if base_asset is None:
            raise PermanentError("thumbnail.no_base", "vídeo da cena de abertura sumiu")
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project.id))
        brand: dict[str, Any] = {"colors": kit.colors if kit else {}}
        logo_asset = (
            await session.get(Asset, kit.logo_asset_id) if kit and kit.logo_asset_id else None
        )
        template = await get_active_template(session, "thumbnail_text", project.id)
        resolved = await SettingsService(session).resolve_for("ai", project.id)
        provider = await ProviderRegistry(
            CredentialService(session, ctx.kek or kek_from_env("")),
            SettingsService(session),
            allow_fake=ctx.allow_fake,
        ).llm(project.id)
        variables: dict[str, Any] = {
            "language": project.language,
            "project_name": project.name,
            "video_title": production.working_title,
            "tone_of_voice": project.tone_of_voice or "",
        }
        system = render(template.system_prompt, variables)
        user = render(template.user_template, variables)
        temperature = float(resolved.values["temperature"])
        rate_key = provider_rate_key(resolved.values)
        base_path = storage.local_path(base_asset.storage_key)
        base_is_image = base_asset.kind == "image"
        logo_path = storage.local_path(logo_asset.storage_key) if logo_asset is not None else None
        project_id, timezone = project.id, project.timezone

    # 2) textos e quadro-base (fora de transação)
    texts, result = await _texts(ctx, provider, rate_key, system, user, temperature)
    variants = [texts.variants[i % len(texts.variants)] for i in range(len(LAYOUTS))]
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="thumbs-", dir=ctx.storage_root))
    try:
        if base_is_image:  # cena de abertura com imagem: não há quadro para extrair
            base_img = Image.open(base_path).convert("RGB")
        else:
            frame = await extract_frame(base_path, work / "frame.png")
            base_img = Image.open(frame).convert("RGB")
        logo_img = Image.open(logo_path) if logo_path is not None else None
        rendered = [
            render_thumbnail(layout, text, base_img, brand, logo=logo_img)
            for layout, text in zip(LAYOUTS, variants, strict=True)
        ]

        # 3) escrita: substitui as variantes da produção
        async with ctx.session_factory() as session:
            await session.execute(delete(Thumbnail).where(Thumbnail.production_id == production_id))
            for index, (layout, text, data) in enumerate(
                zip(LAYOUTS, variants, rendered, strict=True)
            ):
                path = work / f"thumb-{index}.jpg"
                path.write_bytes(data)
                asset = await ingest(
                    session,
                    storage,
                    project_id,
                    path,
                    "thumbnail",
                    source={"provider": "auto-channel", "layout": layout},
                    delete_source=True,
                )
                session.add(
                    Thumbnail(
                        project_id=project_id,
                        production_id=production_id,
                        variant_index=index,
                        text=text,
                        base_asset_id=base_asset.id,
                        asset_id=asset.id,
                        is_selected=index == 0,
                        layout=layout,
                        created_at=utcnow(),
                        updated_at=utcnow(),
                    )
                )
            used = getattr(provider, "last_used", None) or provider.name
            await record_llm_usage(
                session, project_id, used, result, ctx.job_id, today_in(timezone)
            )
            await session.commit()
        return {"variants": len(variants)}
    finally:
        shutil.rmtree(work, ignore_errors=True)
