"""Rotas de credenciais: globais em /credentials e de projeto em /projects/{id}/credentials.

A resposta nunca contém o segredo: só `last4`, `status` e metadados.
"""

import uuid

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from autochannel.api.credentials.schemas import CredentialCreate, CredentialReplace
from autochannel.api.credentials.testers import TESTERS
from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.audit.service import audit_request, client_ip
from autochannel.domain.errors import DomainError
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService, CredentialView, ScopeRef, reactivate

global_router = APIRouter(prefix="/credentials", tags=["credentials"])
project_router = APIRouter(prefix="/projects/{project_id}/credentials", tags=["credentials"])

GLOBAL_SCOPE = ScopeRef("global", None)


class CredentialTestOut(BaseModel):
    status: str  # "ok" ou "unsupported" (o provedor ainda não tem testador)


async def _test(
    session: SessionDep,
    request: Request,
    service: CredentialService,
    credential_id: uuid.UUID,
) -> CredentialTestOut:
    """Testa a conexão. O teste decifra o segredo, então vira linha de auditoria (sem o valor)."""
    credential = await service.get(credential_id)
    project_id = credential.scope_id if credential.scope_type == "project" else None
    tester = TESTERS.get(credential.provider)
    status = "unsupported"
    failure: Exception | None = None
    try:
        secret = await service.reveal(credential_id)  # confirma que a KEK atual lê o segredo
    except Exception as exc:  # KEK trocada: a credencial não é lida
        status, failure = "failed", exc
    else:
        await reactivate(session, credential)  # revalidação explícita (F2-T14)
        if tester is not None:
            try:
                await tester(secret)
                status = "ok"
            except Exception as exc:  # o testador é código de provedor: qualquer falha vira 502
                status, failure = "failed", exc
    await audit_request(
        session,
        request,
        action="credential.test",
        entity="credential",
        entity_id=str(credential.id),
        project_id=project_id,
        after={"provider": credential.provider, "status": status},
    )
    if failure is not None:
        await session.commit()  # a tentativa fica registrada mesmo com a resposta de erro
        raise DomainError(
            code="credential.test_failed",
            title="Falha ao testar a conexão com o provedor",
            status=502,
        ) from failure
    return CredentialTestOut(status=status)


def _service(session: SessionDep, request: Request) -> CredentialService:
    kek: KekProvider = request.app.state.kek
    return CredentialService(session, kek, ip=client_ip(request))


async def _owned(service: CredentialService, credential_id: uuid.UUID, scope: ScopeRef) -> None:
    """A credencial precisa pertencer ao escopo da URL; senão é 404 (sem vazar a existência)."""
    credential = await service.get(credential_id)
    if credential.scope_type != scope.scope_type or credential.scope_id != scope.scope_id:
        raise DomainError(
            code="credential.not_found", title="Credencial não encontrada", status=404
        )


async def _store(
    service: CredentialService, scope: ScopeRef, body: CredentialCreate
) -> CredentialView:
    return await service.store(
        scope,
        provider=body.provider,
        kind=body.kind,
        label=body.label,
        secret=body.secret.get_secret_value(),
        scopes=body.scopes,
    )


# --- Escopo global -----------------------------------------------------------------------


@global_router.get("", response_model=list[CredentialView])
async def list_global_credentials(session: SessionDep, request: Request) -> list[CredentialView]:
    return await _service(session, request).list_for(GLOBAL_SCOPE)


@global_router.post("", status_code=201, response_model=CredentialView)
async def create_global_credential(
    body: CredentialCreate, session: SessionDep, request: Request, response: Response
) -> CredentialView:
    view = await _store(_service(session, request), GLOBAL_SCOPE, body)
    response.headers["Location"] = f"/api/v1/credentials/{view.id}"
    return view


@global_router.put("/{credential_id}", response_model=CredentialView)
async def replace_global_credential(
    credential_id: uuid.UUID, body: CredentialReplace, session: SessionDep, request: Request
) -> CredentialView:
    service = _service(session, request)
    await _owned(service, credential_id, GLOBAL_SCOPE)
    return await service.replace(credential_id, body.secret.get_secret_value())


@global_router.post("/{credential_id}/test", response_model=CredentialTestOut)
async def test_global_credential(
    credential_id: uuid.UUID, session: SessionDep, request: Request
) -> CredentialTestOut:
    service = _service(session, request)
    await _owned(service, credential_id, GLOBAL_SCOPE)
    return await _test(session, request, service, credential_id)


@global_router.delete("/{credential_id}", status_code=204)
async def delete_global_credential(
    credential_id: uuid.UUID, session: SessionDep, request: Request
) -> None:
    service = _service(session, request)
    await _owned(service, credential_id, GLOBAL_SCOPE)
    await service.delete(credential_id)


# --- Escopo de projeto ---------------------------------------------------------------------


@project_router.get("", response_model=list[CredentialView])
async def list_project_credentials(
    context: ProjectContextDep, session: SessionDep, request: Request
) -> list[CredentialView]:
    return await _service(session, request).list_for(ScopeRef("project", context.project_id))


@project_router.post("", status_code=201, response_model=CredentialView)
async def create_project_credential(
    context: ProjectContextDep,
    body: CredentialCreate,
    session: SessionDep,
    request: Request,
    response: Response,
) -> CredentialView:
    view = await _store(_service(session, request), ScopeRef("project", context.project_id), body)
    response.headers["Location"] = f"/api/v1/projects/{context.project_id}/credentials/{view.id}"
    return view


@project_router.put("/{credential_id}", response_model=CredentialView)
async def replace_project_credential(
    context: ProjectContextDep,
    credential_id: uuid.UUID,
    body: CredentialReplace,
    session: SessionDep,
    request: Request,
) -> CredentialView:
    service = _service(session, request)
    await _owned(service, credential_id, ScopeRef("project", context.project_id))
    return await service.replace(credential_id, body.secret.get_secret_value())


@project_router.post("/{credential_id}/test", response_model=CredentialTestOut)
async def test_project_credential(
    context: ProjectContextDep,
    credential_id: uuid.UUID,
    session: SessionDep,
    request: Request,
) -> CredentialTestOut:
    service = _service(session, request)
    await _owned(service, credential_id, ScopeRef("project", context.project_id))
    return await _test(session, request, service, credential_id)


@project_router.delete("/{credential_id}", status_code=204)
async def delete_project_credential(
    context: ProjectContextDep,
    credential_id: uuid.UUID,
    session: SessionDep,
    request: Request,
) -> None:
    service = _service(session, request)
    await _owned(service, credential_id, ScopeRef("project", context.project_id))
    await service.delete(credential_id)
