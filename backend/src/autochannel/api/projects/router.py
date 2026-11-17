"""Rotas de projetos: CRUD, arquivar/restaurar, exclusão com confirmação e exportação."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import Page, PageParams, get_page_params
from autochannel.api.projects.schemas import ProjectCreate, ProjectOut, ProjectUpdate
from autochannel.audit.service import record
from autochannel.db.base import utcnow
from autochannel.db.models.credential import Credential
from autochannel.db.models.project import Project
from autochannel.db.models.setting import Setting
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError
from autochannel.domain.project import ProjectStatus, archive, restore, slugify, validate_slug

router = APIRouter(prefix="/projects", tags=["projects"])


def _snapshot(project: Project) -> dict[str, Any]:
    return ProjectOut.model_validate(project).model_dump(mode="json")


async def _audit(
    session: SessionDep,
    action: str,
    project: Project,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    await record(
        session,
        actor_type="user",
        actor_id=None,
        project_id=project.id,
        action=f"project.{action}",
        entity="project",
        entity_id=str(project.id),
        now=utcnow(),
        before=before,
        after=after,
    )


async def _require_project(session: SessionDep, project_id: uuid.UUID) -> Project:
    project = await projects.get(session, project_id)
    if project is None:
        raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)
    return project


@router.post("", status_code=201, response_model=ProjectOut)
async def create_project(body: ProjectCreate, session: SessionDep, response: Response) -> Any:
    values = body.model_dump(exclude={"slug"})
    values["slug"] = validate_slug(body.slug or slugify(body.name))
    project = await projects.create(session, values)
    await _audit(session, "create", project, after=_snapshot(project))
    response.headers["Location"] = f"/api/v1/projects/{project.id}"
    return ProjectOut.model_validate(project)


@router.get("", response_model=Page[ProjectOut])
async def list_projects(
    session: SessionDep,
    page: Annotated[PageParams, Depends(get_page_params)],
    status: ProjectStatus | None = None,
) -> Any:
    items, next_cursor = await projects.list_page(session, page.limit, page.cursor, status)
    return Page[ProjectOut](
        items=[ProjectOut.model_validate(p) for p in items],
        next_cursor=next_cursor,
    )


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, session: SessionDep) -> Any:
    return ProjectOut.model_validate(await _require_project(session, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(project_id: uuid.UUID, body: ProjectUpdate, session: SessionDep) -> Any:
    project = await _require_project(session, project_id)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "slug" in changes:
        changes["slug"] = validate_slug(changes["slug"])
    before = _snapshot(project)
    updated = await projects.update(session, project, changes)
    await _audit(session, "update", updated, before=before, after=_snapshot(updated))
    return ProjectOut.model_validate(updated)


@router.post("/{project_id}/actions/archive", response_model=ProjectOut)
async def archive_project(project_id: uuid.UUID, session: SessionDep) -> Any:
    project = await _require_project(session, project_id)
    before = _snapshot(project)
    project.status = archive(project.status)
    await session.flush()
    await _audit(session, "archive", project, before=before, after=_snapshot(project))
    return ProjectOut.model_validate(project)


@router.post("/{project_id}/actions/restore", response_model=ProjectOut)
async def restore_project(project_id: uuid.UUID, session: SessionDep) -> Any:
    project = await _require_project(session, project_id)
    before = _snapshot(project)
    project.status = restore(project.status)
    await session.flush()
    await _audit(session, "restore", project, before=before, after=_snapshot(project))
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    confirm: str | None = None,
) -> None:
    if confirm != context.slug:
        raise DomainError(
            code="project.confirm_required",
            title="Confirmação obrigatória",
            status=400,
            detail="Envie ?confirm=<slug do projeto> para excluir.",
        )
    project = await _require_project(session, project_id)
    # Credenciais do projeto não têm FK: apagam-se junto com ele (ver TODO em settings, F0-T12).
    await session.execute(
        delete(Credential).where(
            Credential.scope_type == "project", Credential.scope_id == project.id
        )
    )
    await _audit(session, "delete", project, before=_snapshot(project))
    await projects.delete(session, project)


@router.get("/{project_id}/export")
async def export_project(project_id: uuid.UUID, session: SessionDep) -> JSONResponse:
    project = await _require_project(session, project_id)
    # Só camadas de configuração do projeto; credenciais nunca entram na exportação.
    layers = (
        await session.execute(
            select(Setting)
            .where(Setting.scope_type == "project", Setting.scope_id == project.id)
            .order_by(Setting.namespace)
        )
    ).scalars()
    body = {
        "project": ProjectOut.model_validate(project).model_dump(mode="json"),
        "settings": [
            {"namespace": row.namespace, "value": dict(row.value), "version": row.version}
            for row in layers
        ],
        "exported_at": utcnow().isoformat(),
    }
    return JSONResponse(
        content=body,
        headers={"Content-Disposition": f'attachment; filename="{project.slug}-export.json"'},
    )
