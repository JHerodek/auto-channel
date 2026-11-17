"""Rotas de projetos: CRUD, arquivar/restaurar, exclusão com confirmação e exportação."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import Page, PageParams, get_page_params
from autochannel.api.projects.schemas import ProjectCreate, ProjectOut, ProjectUpdate
from autochannel.audit.service import audit_request, redact
from autochannel.db.base import utcnow
from autochannel.db.models.credential import Credential
from autochannel.db.models.project import Project
from autochannel.db.models.setting import Setting
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError
from autochannel.domain.project import (
    ProjectStatus,
    archive,
    numbered_slug,
    restore,
    slug_from_name,
    validate_slug,
)

router = APIRouter(prefix="/projects", tags=["projects"])

# Colunas que não aceitam nulo: `null` no PATCH é ignorado. As demais podem ser limpas.
NON_NULLABLE = frozenset({"name", "slug", "language", "timezone", "automation_level"})
MAX_SLUG_ATTEMPTS = 50


def _snapshot(project: Project) -> dict[str, Any]:
    return ProjectOut.model_validate(project).model_dump(mode="json")


async def _audit(
    session: SessionDep,
    request: Request,
    action: str,
    project: Project,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    await audit_request(
        session,
        request,
        action=f"project.{action}",
        entity="project",
        entity_id=str(project.id),
        project_id=project.id,
        before=before,
        after=after,
    )


async def _require_project(session: SessionDep, project_id: uuid.UUID) -> Project:
    project = await projects.get(session, project_id)
    if project is None:
        raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)
    return project


async def _create_with_free_slug(session: SessionDep, body: ProjectCreate) -> Project:
    """Slug pedido vale ou falha (409). Slug derivado do nome ganha `-2`, `-3`… se colidir."""
    values = body.model_dump(exclude={"slug"})
    if body.slug:
        values["slug"] = validate_slug(body.slug)
        return await projects.create(session, values)
    base = slug_from_name(body.name)
    for number in range(1, MAX_SLUG_ATTEMPTS + 1):
        values["slug"] = validate_slug(base if number == 1 else numbered_slug(base, number))
        try:
            return await projects.create(session, values)
        except DomainError as exc:
            if exc.code != "project.slug_taken":
                raise
    raise DomainError(code="project.slug_taken", title="Slug já existe", status=409)


@router.post("", status_code=201, response_model=ProjectOut)
async def create_project(
    body: ProjectCreate, session: SessionDep, request: Request, response: Response
) -> Any:
    project = await _create_with_free_slug(session, body)
    await _audit(session, request, "create", project, after=_snapshot(project))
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
async def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, session: SessionDep, request: Request
) -> Any:
    project = await _require_project(session, project_id)
    changes = {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if value is not None or key not in NON_NULLABLE
    }
    if "slug" in changes:
        changes["slug"] = validate_slug(changes["slug"])
    before = _snapshot(project)
    updated = await projects.update(session, project, changes)
    await _audit(session, request, "update", updated, before=before, after=_snapshot(updated))
    return ProjectOut.model_validate(updated)


@router.post("/{project_id}/actions/archive", response_model=ProjectOut)
async def archive_project(project_id: uuid.UUID, session: SessionDep, request: Request) -> Any:
    project = await _require_project(session, project_id)
    before = _snapshot(project)
    project.status = archive(project.status)
    await session.flush()
    await _audit(session, request, "archive", project, before=before, after=_snapshot(project))
    return ProjectOut.model_validate(project)


@router.post("/{project_id}/actions/restore", response_model=ProjectOut)
async def restore_project(project_id: uuid.UUID, session: SessionDep, request: Request) -> Any:
    project = await _require_project(session, project_id)
    before = _snapshot(project)
    project.status = restore(project.status)
    await session.flush()
    await _audit(session, request, "restore", project, before=before, after=_snapshot(project))
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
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
    # Credenciais e configurações do projeto não têm FK: saem junto com ele, e a auditoria
    # registra quantas foram removidas (nunca o conteúdo).
    credentials = await session.execute(
        delete(Credential).where(
            Credential.scope_type == "project", Credential.scope_id == project.id
        )
    )
    settings = await session.execute(
        delete(Setting).where(Setting.scope_type == "project", Setting.scope_id == project.id)
    )
    await _audit(
        session,
        request,
        "delete",
        project,
        before=_snapshot(project),
        after={
            "removed_credentials": credentials.rowcount,  # type: ignore[attr-defined]
            "removed_settings": settings.rowcount,  # type: ignore[attr-defined]
        },
    )
    await projects.delete(session, project)


@router.get("/{project_id}/export")
async def export_project(project_id: uuid.UUID, session: SessionDep) -> JSONResponse:
    project = await _require_project(session, project_id)
    # Só camadas de configuração do projeto; credenciais nunca entram na exportação, e o
    # conteúdo das camadas passa pela redação por garantia.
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
            {"namespace": row.namespace, "value": redact(dict(row.value)), "version": row.version}
            for row in layers
        ],
        "exported_at": utcnow().isoformat(),
    }
    return JSONResponse(
        content=body,
        headers={"Content-Disposition": f'attachment; filename="{project.slug}-export.json"'},
    )
