"""Roteiro da produção: versão atual, histórico e edição (que cria nova versão).

Versões são imutáveis: `PUT` grava outra versão e reexecuta os guardrails.
"""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.domain.errors import DomainError
from autochannel.domain.script_diff import diff_scripts
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.script import persist_version
from autochannel.pipeline.script_schema import validate_script
from autochannel.providers.llm.prompts.schemas import ScriptOut

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["scripts"])
EDITABLE_STATUS = "SCRIPT_REVIEW"


class SceneRowOut(BaseModel):
    position: int
    section: Literal["hook", "summary", "body", "cta"]
    narration_text: str
    caption_text: str
    visual_query_en: str
    target_duration_s: float
    content_hash: str


class ScriptDetailOut(BaseModel):
    """Versão atual do roteiro com as cenas e o relatório de guardrails."""

    id: str
    version: int
    kind: str
    content: dict[str, Any]
    guardrail_report: dict[str, Any] | None = None
    model: str
    created_at: str
    scenes: list[SceneRowOut]


class WordChangeOut(BaseModel):
    op: Literal["equal", "insert", "delete"]
    text: str


class SceneDiffOut(BaseModel):
    status: Literal["unchanged", "edited", "added", "removed"]
    before_position: int | None
    after_position: int | None
    words: list[WordChangeOut]


class ScriptVersionOut(BaseModel):
    id: str
    version: int
    model: str
    created_at: str


async def _scene_rows(session: SessionDep, script_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(Scene).where(Scene.script_id == script_id).order_by(Scene.position)
    )
    return [
        {
            "position": scene.position,
            "section": scene.section,
            "narration_text": scene.narration_text,
            "caption_text": scene.caption_text,
            "visual_query_en": scene.visual_query_en,
            "target_duration_s": scene.target_duration_s,
            "content_hash": scene.content_hash,
        }
        for scene in rows.scalars().all()
    ]


def _script_out(script: Script, scenes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": str(script.id),
        "version": script.version,
        "kind": script.kind,
        "content": script.content,
        "guardrail_report": script.guardrail_report,
        "model": script.model,
        "created_at": script.created_at.isoformat(),
        "scenes": scenes,
    }


async def _current(session: SessionDep, production: Production) -> Script | None:
    if production.current_script_id is None:
        return None
    return await session.get(Script, production.current_script_id)


@router.get("/script", response_model=ScriptDetailOut)
async def get_current_script(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> dict[str, Any]:
    production = await get_production_or_404(session, context.project_id, production_id)
    script = await _current(session, production)
    if script is None:
        raise DomainError(code="script.not_found", title="Ainda não há roteiro", status=404)
    return _script_out(script, await _scene_rows(session, script.id))


@router.get("/scripts", response_model=list[ScriptVersionOut])
async def list_script_versions(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[dict[str, Any]]:
    await get_production_or_404(session, context.project_id, production_id)
    rows = await session.execute(
        select(Script).where(Script.production_id == production_id).order_by(Script.version)
    )
    return [
        {
            "id": str(s.id),
            "version": s.version,
            "model": s.model,
            "created_at": s.created_at.isoformat(),
        }
        for s in rows.scalars().all()
    ]


@router.put("/script", response_model=ScriptDetailOut)
async def edit_script(
    production_id: uuid.UUID,
    body: ScriptOut,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> dict[str, Any]:
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.status != EDITABLE_STATUS:
        raise DomainError(
            code="script.not_editable",
            title="O roteiro só pode ser editado em revisão",
            status=409,
            detail=f"A produção está em {production.status}.",
        )
    validate_script(body, float(production.target_duration_s or 480))
    now = utcnow()
    script = await persist_version(
        session,
        project_id=context.project_id,
        production_id=production_id,
        content=body,
        model="manual",
        prompt_template_id=None,
        prompt_version=None,
        tokens_in=0,
        tokens_out=0,
    )
    await enqueue(
        session,
        "script.guardrails",
        {"script_id": str(script.id)},
        now=now,
        project_id=context.project_id,
        idempotency_key=f"guardrails:{script.id}",
    )
    await session.commit()
    return _script_out(script, await _scene_rows(session, script.id))


async def _narrations_of(session: SessionDep, production_id: uuid.UUID, version: int) -> list[str]:
    script = await session.scalar(
        select(Script).where(
            Script.production_id == production_id,
            Script.kind == "long",
            Script.version == version,
        )
    )
    if script is None:
        raise DomainError(code="script.not_found", title="Versão não encontrada", status=404)
    rows = await _scene_rows(session, script.id)
    return [str(row["narration_text"]) for row in rows]


@router.get("/scripts/diff", response_model=list[SceneDiffOut])
async def diff_script_versions(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    from_version: Annotated[int, Query(alias="from", ge=1)],
    to_version: Annotated[int, Query(alias="to", ge=1)],
) -> list[dict[str, Any]]:
    """Compara duas versões do roteiro longo cena a cena (F3-T04, passo 2)."""
    await get_production_or_404(session, context.project_id, production_id)
    before = await _narrations_of(session, production_id, from_version)
    after = await _narrations_of(session, production_id, to_version)
    return [
        {
            "status": diff.status,
            "before_position": diff.before_position,
            "after_position": diff.after_position,
            "words": [{"op": w.op, "text": w.text} for w in diff.words],
        }
        for diff in diff_scripts(before, after)
    ]


@router.get("/scripts/{version}", response_model=ScriptDetailOut)
async def get_script_version(
    production_id: uuid.UUID,
    version: int,
    session: SessionDep,
    context: ProjectContextDep,
) -> dict[str, Any]:
    """Uma versão específica do roteiro longo, para comparação no Histórico (F3-T04)."""
    await get_production_or_404(session, context.project_id, production_id)
    script = await session.scalar(
        select(Script).where(
            Script.production_id == production_id,
            Script.kind == "long",
            Script.version == version,
        )
    )
    if script is None:
        raise DomainError(code="script.not_found", title="Versão não encontrada", status=404)
    return _script_out(script, await _scene_rows(session, script.id))


@router.post("/scripts/{version}/actions/restore", response_model=ScriptDetailOut)
async def restore_script_version(
    production_id: uuid.UUID,
    version: int,
    session: SessionDep,
    context: ProjectContextDep,
) -> dict[str, Any]:
    """Restaura uma versão antiga criando uma NOVA versão com o mesmo conteúdo (F3-T04).

    O histórico nunca é reescrito: a versão antiga continua onde estava.
    """
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.status != EDITABLE_STATUS:
        raise DomainError(
            code="script.not_editable",
            title="O roteiro só pode ser restaurado em revisão",
            status=409,
            detail=f"A produção está em {production.status}.",
        )
    old = await session.scalar(
        select(Script).where(
            Script.production_id == production_id,
            Script.kind == "long",
            Script.version == version,
        )
    )
    if old is None:
        raise DomainError(code="script.not_found", title="Versão não encontrada", status=404)
    old_scenes = (
        (
            await session.execute(
                select(Scene).where(Scene.script_id == old.id).order_by(Scene.position)
            )
        )
        .scalars()
        .all()
    )
    content = ScriptOut.model_validate(
        {
            "hook": old.content.get("hook", ""),
            "summary": old.content.get("summary", ""),
            "cta": old.content.get("cta", ""),
            "disclaimer": old.content.get("disclaimer", ""),
            "scenes": [
                {
                    "section": scene.section,
                    "narration_text": scene.narration_text,
                    "caption_text": scene.caption_text,
                    "visual_query_en": scene.visual_query_en,
                    "target_duration_s": scene.target_duration_s,
                }
                for scene in old_scenes
            ],
        }
    )
    script = await persist_version(
        session,
        project_id=context.project_id,
        production_id=production_id,
        content=content,
        model=f"restore:v{version}",
        prompt_template_id=None,
        prompt_version=None,
        tokens_in=0,
        tokens_out=0,
    )
    await enqueue(
        session,
        "script.guardrails",
        {"script_id": str(script.id)},
        now=utcnow(),
        project_id=context.project_id,
        idempotency_key=f"guardrails:{script.id}",
    )
    await session.commit()
    return _script_out(script, await _scene_rows(session, script.id))
