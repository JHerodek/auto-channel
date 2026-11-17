"""Rotas de configurações em camadas: globais e de projeto, por namespace.

`PUT` substitui a camada inteira; para restaurar a herança de um campo, o cliente reenvia
o dicionário sem ele (é o que a tela da F0-T18b faz).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body
from pydantic import BaseModel

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import record
from autochannel.db.base import utcnow
from autochannel.settings.registry import Scope
from autochannel.settings.resolver import ResolvedSettings
from autochannel.settings.service import SettingsService, get_spec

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
    action: str,
    project_id: uuid.UUID | None,
    namespace: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    await record(
        session,
        actor_type="user",
        actor_id=None,
        project_id=project_id,
        action=action,
        entity="settings",
        entity_id=namespace,
        now=utcnow(),
        before=before,
        after=after,
    )


@global_router.put("/{namespace}", response_model=LayerOut)
async def put_global_settings(
    namespace: str, session: SessionDep, value: Annotated[dict[str, Any], Body()]
) -> LayerOut:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.GLOBAL, None, namespace)
    row = await service.put_layer(Scope.GLOBAL, None, namespace, value)
    await _audit_layer(session, "settings.put", None, namespace, before, dict(row.value))
    return LayerOut(namespace=namespace, value=dict(row.value), version=row.version)


@global_router.delete("/{namespace}", status_code=204)
async def delete_global_settings(namespace: str, session: SessionDep) -> None:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.GLOBAL, None, namespace)
    await service.delete_layer(Scope.GLOBAL, None, namespace)
    await _audit_layer(session, "settings.delete", None, namespace, before, None)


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
    return await _layer_out(service, Scope.PROJECT, context.project_id, namespace)


@project_router.put("/{namespace}", response_model=LayerOut)
async def put_project_settings(
    context: ProjectContextDep,
    namespace: str,
    session: SessionDep,
    value: Annotated[dict[str, Any], Body()],
) -> LayerOut:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.PROJECT, context.project_id, namespace)
    row = await service.put_layer(Scope.PROJECT, context.project_id, namespace, value)
    await _audit_layer(
        session, "settings.put", context.project_id, namespace, before, dict(row.value)
    )
    return LayerOut(namespace=namespace, value=dict(row.value), version=row.version)


@project_router.delete("/{namespace}", status_code=204)
async def delete_project_settings(
    context: ProjectContextDep, namespace: str, session: SessionDep
) -> None:
    service = SettingsService(session)
    before = await _layer_value(service, Scope.PROJECT, context.project_id, namespace)
    await service.delete_layer(Scope.PROJECT, context.project_id, namespace)
    await _audit_layer(session, "settings.delete", context.project_id, namespace, before, None)
