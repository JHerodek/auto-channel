"""Shorts da produção (F3-T01, tela no F3-T28): gerar o roteiro curto, gerar o vídeo 9:16 e escolher
o modo vertical (fundo borrado ou corte central).

O Short tem roteiro próprio. Gerar o roteiro enfileira `script.generate` (kind=short); gerar o vídeo
enfileira a resolução dos clipes do Short, que segue para a narração, o alinhamento das palavras, o
áudio mestre 9:16 e a timeline curta (F3-T01).
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.render import Render
from autochannel.db.models.script import Script
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}/shorts", tags=["shorts"]
)
SHORT_VARIANT = "short_9x16"


class ShortScriptOut(BaseModel):
    id: uuid.UUID
    version: int
    stale: bool  # o roteiro longo mudou depois deste Short


class ShortRenderOut(BaseModel):
    status: str
    asset_id: uuid.UUID | None


class ShortsOut(BaseModel):
    can_generate_script: bool  # precisa do roteiro longo antes
    script: ShortScriptOut | None
    render: ShortRenderOut | None
    vertical_mode: Literal["blur_bg", "crop_center"]


class VerticalModeIn(BaseModel):
    mode: Literal["blur_bg", "crop_center"]


async def _short_script(session: SessionDep, production_id: uuid.UUID) -> Script | None:
    return await session.scalar(
        select(Script)
        .where(Script.production_id == production_id, Script.kind == "short")
        .order_by(Script.version.desc())
        .limit(1)
    )


@router.get("", response_model=ShortsOut)
async def get_shorts(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> ShortsOut:
    production = await get_production_or_404(session, context.project_id, production_id)
    script = await _short_script(session, production_id)
    render = await session.scalar(
        select(Render)
        .where(Render.production_id == production_id, Render.variant == SHORT_VARIANT)
        .order_by(Render.version.desc())
        .limit(1)
    )
    video = (await SettingsService(session).resolve_for("video", context.project_id)).values
    stale = bool(script and (script.content or {}).get("stale"))
    return ShortsOut(
        can_generate_script=production.current_script_id is not None,
        script=ShortScriptOut(id=script.id, version=script.version, stale=stale)
        if script
        else None,
        render=ShortRenderOut(status=render.status, asset_id=render.output_asset_id)
        if render
        else None,
        vertical_mode=video.get("vertical_mode", "blur_bg"),
    )


@router.post("/actions/generate-script", status_code=202)
async def generate_short_script(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> JSONResponse:
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.current_script_id is None:
        raise DomainError(
            code="script.not_found",
            title="Gere o roteiro longo antes do Short",
            status=409,
        )
    job = await enqueue(
        session,
        "script.generate",
        {"production_id": str(production_id), "kind": "short"},
        now=utcnow(),
        project_id=context.project_id,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/actions/render", status_code=202)
async def render_short(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> JSONResponse:
    await get_production_or_404(session, context.project_id, production_id)
    script = await _short_script(session, production_id)
    if script is None:
        raise DomainError(
            code="script.short_missing",
            title="Gere o roteiro do Short antes",
            status=409,
        )
    job = await enqueue(
        session,
        "assets.resolve",
        {"production_id": str(production_id), "kind": "short"},
        now=utcnow(),
        project_id=context.project_id,
    )
    await session.commit()
    # Roteiro curto desatualizado (o longo mudou depois dele): renderiza mesmo assim, mas avisa.
    warnings = ["script.short_stale"] if (script.content or {}).get("stale") else []
    return JSONResponse(status_code=202, content={"job_id": str(job.id), "warnings": warnings})


@router.put("/vertical-mode", response_model=ShortsOut)
async def set_vertical_mode(
    production_id: uuid.UUID,
    body: VerticalModeIn,
    session: SessionDep,
    context: ProjectContextDep,
) -> ShortsOut:
    """Muda só `vertical_mode` na camada do projeto; as outras configurações de vídeo ficam."""
    service = SettingsService(session)
    layer: dict[str, Any] = dict(
        await service.get_layer(Scope.PROJECT, context.project_id, "video") or {}
    )
    layer["vertical_mode"] = body.mode
    await service.put_layer(Scope.PROJECT, context.project_id, "video", layer)
    await session.commit()
    return await get_shorts(production_id, session, context)
