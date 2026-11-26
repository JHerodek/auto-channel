"""Rotas de configurações em camadas: globais e de projeto, por namespace.

`PUT` substitui a camada inteira; para restaurar a herança de um campo, o cliente reenvia
o dicionário sem ele (é o que a tela da F0-T18b faz).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request
from pydantic import BaseModel, Field

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request
from autochannel.providers.video.comfyui import check_connection
from autochannel.settings.registry import Scope
from autochannel.settings.resolver import ResolvedSettings
from autochannel.settings.service import SettingsService, ensure_scope, get_spec

global_router = APIRouter(prefix="/settings", tags=["settings"])
project_router = APIRouter(prefix="/projects/{project_id}/settings", tags=["settings"])


class LayerOut(BaseModel):
    namespace: str
    value: dict[str, Any]
    version: int | None


class ResolvedOut(BaseModel):
    namespace: str
    values: dict[str, Any]
    origins: dict[str, str]


def _resolved_out(namespace: str, resolved: ResolvedSettings) -> ResolvedOut:
    return ResolvedOut(namespace=namespace, values=resolved.values, origins=resolved.origins)


async def _layer_out(
    service: SettingsService, scope: Scope, scope_id: uuid.UUID | None, namespace: str
) -> LayerOut:
    row = await service.row(scope, scope_id, namespace)
    if row is None:
        return LayerOut(namespace=namespace, value={}, version=None)
    return LayerOut(namespace=namespace, value=dict(row.value), version=row.version)


async def _layer_value(
    service: SettingsService, scope: Scope, scope_id: uuid.UUID | None, namespace: str
) -> dict[str, Any] | None:
    row = await service.row(scope, scope_id, namespace)
    return None if row is None else dict(row.value)


# --- Escopo global -----------------------------------------------------------------------


@global_router.get("/{namespace}", response_model=LayerOut | ResolvedOut)
async def get_global_settings(
    namespace: str, session: SessionDep, resolved: bool = False
) -> LayerOut | ResolvedOut:
    service = SettingsService(session)
    get_spec(namespace)
    if resolved:
        return _resolved_out(namespace, await service.resolve_for(namespace))
    return await _layer_out(service, Scope.GLOBAL, None, namespace)


async def _audit_layer(
    session: SessionDep,
    request: Request,
    action: str,
    project_id: uuid.UUID | None,
    namespace: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    await audit_request(
        session,
        request,
        action=action,
        entity="settings",
        entity_id=namespace,
        project_id=project_id,
        before=before,
        after=after,
    )


class ComfyTestIn(BaseModel):
    url: str = Field(min_length=1, max_length=300)
    workflow: str = Field(default="wan22_5b_t2v@v1", max_length=64)


@global_router.post("/video_gen/actions/test-comfyui")
async def test_comfyui_connection(body: ComfyTestIn, session: SessionDep) -> dict[str, Any]:
    """Testa o ComfyUI: alcance, GPU/VRAM e o workflow (F3-T26). Só leitura; não salva nada.

    `allow_remote` vem só das Configurações salvas: o corpo da requisição não o libera.
    """
    saved = (await SettingsService(session).resolve_for("video_gen")).values
    allow_remote = bool((saved.get("comfyui") or {}).get("allow_remote", False))
    return await check_connection(body.url, body.workflow, allow_remote=allow_remote)


@global_router.put("/{namespace}", response_model=LayerOut)
async def put_global_settings(
    namespace: str,
    session: SessionDep,
    request: Request,
    value: Annotated[dict[str, Any], Body()],
) -> LayerOut:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.GLOBAL, None, namespace)
    row = await service.put_layer(Scope.GLOBAL, None, namespace, value)
    await _audit_layer(session, request, "settings.put", None, namespace, before, dict(row.value))
    return LayerOut(namespace=namespace, value=dict(row.value), version=row.version)


@global_router.delete("/{namespace}", status_code=204)
async def delete_global_settings(namespace: str, session: SessionDep, request: Request) -> None:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.GLOBAL, None, namespace)
    await service.delete_layer(Scope.GLOBAL, None, namespace)
    await _audit_layer(session, request, "settings.delete", None, namespace, before, None)


# --- Escopo de projeto ---------------------------------------------------------------------


@project_router.get("/{namespace}", response_model=LayerOut | ResolvedOut)
async def get_project_settings(
    context: ProjectContextDep,
    namespace: str,
    session: SessionDep,
    resolved: bool = False,
) -> LayerOut | ResolvedOut:
    service = SettingsService(session)
    get_spec(namespace)
    if resolved:
        return _resolved_out(
            namespace, await service.resolve_for(namespace, project_id=context.project_id)
        )
    ensure_scope(namespace, Scope.PROJECT)  # a camada crua só existe nos escopos aceitos
    return await _layer_out(service, Scope.PROJECT, context.project_id, namespace)


@project_router.put("/{namespace}", response_model=LayerOut)
async def put_project_settings(
    context: ProjectContextDep,
    namespace: str,
    session: SessionDep,
    request: Request,
    value: Annotated[dict[str, Any], Body()],
) -> LayerOut:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.PROJECT, context.project_id, namespace)
    row = await service.put_layer(Scope.PROJECT, context.project_id, namespace, value)
    await _audit_layer(
        session, request, "settings.put", context.project_id, namespace, before, dict(row.value)
    )
    return LayerOut(namespace=namespace, value=dict(row.value), version=row.version)


@project_router.delete("/{namespace}", status_code=204)
async def delete_project_settings(
    context: ProjectContextDep, namespace: str, session: SessionDep, request: Request
) -> None:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.PROJECT, context.project_id, namespace)
    await service.delete_layer(Scope.PROJECT, context.project_id, namespace)
    await _audit_layer(
        session, request, "settings.delete", context.project_id, namespace, before, None
    )
