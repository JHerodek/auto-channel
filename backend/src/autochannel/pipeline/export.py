"""Exportar a produção para publicação manual (F1-T25, ARQUITETURA §5.6).

A transição `export` (REVIEW→EXPORTED) é aplicada pelo endpoint de ação, que já confere a
conformidade e enfileira `export.package`. O job só monta a pasta: `video.mp4`, `thumbnail.jpg`
e `metadados.txt` em `data/exports/<slug do canal>/<AAAA-MM-DD>-<título>/`. O caminho fica no
`result` do job, e a API o devolve em `GET /productions/{id}/export`.
"""

import asyncio
import shutil
import unicodedata
import uuid
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.render import Render
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.compliance import compliance_report, latest_seo

MAX_NAME = 80
_INVALID = frozenset('<>:"/\\|?*')
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
EXPORT_DIR = "exports"
METADATA_FILE = "metadados.txt"


def safe_name(text: str, max_len: int = MAX_NAME) -> str:
    """Nome de arquivo válido no Windows: sem caracteres proibidos, sem nomes reservados."""
    kept = "".join(
        ch for ch in text if ch not in _INVALID and not unicodedata.category(ch).startswith("C")
    )
    cleaned = " ".join(kept.split())[:max_len].rstrip(" .")
    if not cleaned:
        return "sem titulo"
    stem = cleaned.split(".")[0].upper()
    if stem in _RESERVED:
        return f"_{cleaned}"
    return cleaned


def _yes_no(value: bool) -> str:
    return "sim" if value else "não"


def build_metadata_text(
    *,
    title: str,
    description: str,
    tags: list[str],
    hashtags: list[str],
    synthetic: bool,
    made_for_kids: bool,
) -> str:
    """Texto de `metadados.txt` em pt-BR. O horário de publicação fica com quem publica."""
    sections = [
        ("TÍTULO", title),
        ("DESCRIÇÃO", description),
        ("TAGS", ", ".join(tags)),
        ("HASHTAGS", " ".join(hashtags)),
        (
            "AGENDAMENTO SUGERIDO",
            "Não definido: escolha o horário ao publicar.",
        ),
        (
            "CONFORMIDADE",
            f"Conteúdo sintético: {_yes_no(synthetic)} · Para crianças: {_yes_no(made_for_kids)}",
        ),
    ]
    return "\n\n".join(f"{heading}\n{body}" for heading, body in sections) + "\n"


async def _latest_done_render(session: AsyncSession, production_id: uuid.UUID) -> Render | None:
    return await session.scalar(
        select(Render)
        .where(
            Render.production_id == production_id,
            Render.status == "done",
            # o vídeo longo; prévia de trecho (`range`) e Short não são o pacote exportado
            Render.variant == "long_16x9",
        )
        .order_by(Render.version.desc())
        .limit(1)
    )


@job_handler("export.package")
async def export_package(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    exports_root = ctx.storage_root.parent / EXPORT_DIR

    # 1) leitura: conformidade, render, SEO e thumbnail escolhida
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        report = await compliance_report(session, production, project)
        if report.blocking:
            raise PermanentError("compliance.blocking", "conformidade reprovada: não exporta")
        render = await _latest_done_render(session, production.id)
        if render is None or render.output_asset_id is None:
            raise PermanentError("export.no_render", "não há render pronto para exportar")
        video = await session.get(Asset, render.output_asset_id)
        if video is None:
            raise PermanentError("export.no_render", "o arquivo do render sumiu")
        seo = await latest_seo(session, production.id)
        if seo is None:
            raise PermanentError("export.no_seo", "gere o SEO antes de exportar")
        thumbnail_path = await _selected_thumbnail(session, ctx, production)
        video_path = ctx.storage_root / video.storage_key
        local_day = utcnow().astimezone(ZoneInfo(project.timezone)).date()
        channel_slug = safe_name(project.slug)
        folder = safe_name(f"{local_day.isoformat()}-{seo.title}")
        metadata = build_metadata_text(
            title=seo.title,
            description=seo.description,
            tags=list(seo.tags),
            hashtags=list(seo.hashtags),
            synthetic=seo.synthetic_content,
            made_for_kids=seo.made_for_kids,
        )

    # 2) escrita fora da sessão
    destination = exports_root / channel_slug / folder
    await asyncio.to_thread(destination.mkdir, parents=True, exist_ok=True)
    files = ["video.mp4", METADATA_FILE]
    await asyncio.to_thread(shutil.copy2, video_path, destination / "video.mp4")
    if thumbnail_path is not None:
        await asyncio.to_thread(shutil.copy2, thumbnail_path, destination / "thumbnail.jpg")
        files.insert(1, "thumbnail.jpg")
    await asyncio.to_thread((destination / METADATA_FILE).write_text, metadata, "utf-8")
    return {"path": str(destination), "files": files}


async def _selected_thumbnail(
    session: AsyncSession, ctx: JobContext, production: Production
) -> Path | None:
    thumbnail = None
    if production.selected_thumbnail_id is not None:
        thumbnail = await session.get(Thumbnail, production.selected_thumbnail_id)
    if thumbnail is None:
        thumbnail = await session.scalar(
            select(Thumbnail).where(
                Thumbnail.production_id == production.id, Thumbnail.is_selected.is_(True)
            )
        )
    if thumbnail is None or thumbnail.asset_id is None or ctx.storage_root is None:
        return None
    asset = await session.get(Asset, thumbnail.asset_id)
    return ctx.storage_root / asset.storage_key if asset is not None else None
