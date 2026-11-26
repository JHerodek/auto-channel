"""Endpoints do login opcional (`/api/v1/auth/*`, ADR-012)."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.auth import service
from autochannel.api.auth.guard import SESSION_COOKIE
from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.user import User
from autochannel.domain.errors import DomainError

router = APIRouter(prefix="/auth", tags=["auth"])


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class RecoverIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)


class RecoveryCodeOut(BaseModel):
    recovery_code: str


class AuthStatusOut(BaseModel):
    login_enabled: bool
    authenticated: bool


@asynccontextmanager
async def _committing_failures(session: AsyncSession) -> AsyncIterator[None]:
    """A rota de erro não dá commit sozinha; a contagem de falhas precisa ser gravada."""
    try:
        yield
    except DomainError:
        await session.commit()
        raise


async def _singleton(session: SessionDep) -> User | None:
    result: User | None = (
        await session.execute(select(User).where(User.singleton.is_(True)))
    ).scalar_one_or_none()
    return result


async def _audit(session: SessionDep, request: Request, action: str) -> None:
    """Linha de auditoria da ação (nunca a senha, o código nem o token)."""
    await audit_request(session, request, action=action, entity="user", entity_id="local")


def _is_hybrid(request: Request) -> bool:
    return bool(request.app.state.deploy_profile == "hybrid")


def _set_session_cookie(response: Response, token: str, *, secure: bool = False) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )


@router.get("/status", response_model=AuthStatusOut)
async def auth_status(request: Request, session: SessionDep) -> AuthStatusOut:
    """Só consulta: não renova a inatividade da sessão."""
    user = await _singleton(session)
    if user is None or not user.login_enabled:
        return AuthStatusOut(login_enabled=False, authenticated=True)
    authenticated = await service.is_authenticated(
        session,
        request.cookies.get(SESSION_COOKIE),
        utcnow(),
        user.auto_lock_minutes,
        touch=False,
    )
    return AuthStatusOut(login_enabled=True, authenticated=authenticated)


@router.post("/login", status_code=204)
async def login(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> None:
    async with _committing_failures(session):
        token = await service.login(session, body.password, utcnow())
    _set_session_cookie(response, token, secure=_is_hybrid(request))


@router.post("/logout", status_code=204)
async def logout(request: Request, session: SessionDep, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await service.logout(session, token, utcnow())
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/enable", response_model=RecoveryCodeOut)
async def enable(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> RecoveryCodeOut:
    """Liga o login e já abre a sessão de quem acabou de digitar a senha."""
    if request.app.state.deploy_profile == "hybrid":
        raise DomainError(
            code="auth.already_required_in_hybrid",
            title="O login já é obrigatório no painel online",
            status=409,
        )
    code = await service.enable_login(session, body.password)
    token = await service.login(session, body.password, utcnow())
    _set_session_cookie(response, token, secure=_is_hybrid(request))
    await _audit(session, request, "auth.enable")
    return RecoveryCodeOut(recovery_code=code)


@router.post("/disable", status_code=204)
async def disable(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> None:
    if request.app.state.deploy_profile == "hybrid":
        raise DomainError(
            code="auth.login_required_in_hybrid",
            title="Login obrigatório no painel online",
            status=403,
        )
    async with _committing_failures(session):
        await service.disable_login(session, body.password, utcnow())
    await _audit(session, request, "auth.disable")
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn, session: SessionDep, request: Request, response: Response
) -> None:
    """Troca a senha, derruba as outras sessões e abre uma nova para quem trocou."""
    now = utcnow()
    async with _committing_failures(session):
        await service.change_password(session, body.old_password, body.new_password, now)
    token = await service.login(session, body.new_password, now)
    _set_session_cookie(response, token, secure=_is_hybrid(request))
    await _audit(session, request, "auth.change_password")


@router.post("/recovery-code", response_model=RecoveryCodeOut)
async def regenerate_recovery_code(
    body: PasswordIn, session: SessionDep, request: Request
) -> RecoveryCodeOut:
    async with _committing_failures(session):
        code = await service.regenerate_recovery_code(session, body.password, utcnow())
    await _audit(session, request, "auth.recovery_code_regenerated")
    return RecoveryCodeOut(recovery_code=code)


@router.post("/recover", status_code=204)
async def recover(body: RecoverIn, session: SessionDep, request: Request) -> None:
    async with _committing_failures(session):
        await service.recover(session, body.code, utcnow())
    await _audit(session, request, "auth.recover")


class SetupIn(BaseModel):
    password: str = Field(min_length=12, max_length=256)
    setup_token: str = Field(min_length=1, max_length=256)


@router.post("/setup", status_code=204)
async def setup(body: SetupIn, session: SessionDep, request: Request, response: Response) -> None:
    """Primeiro acesso do painel online (F6-T05): senha nova com o token de setup, uso único."""
    if request.app.state.deploy_profile != "hybrid":
        raise DomainError(code="auth.setup_not_available", title="Não disponível", status=404)
    expected: str = request.app.state.setup_token
    if not expected or not hmac.compare_digest(body.setup_token.encode(), expected.encode()):
        raise DomainError(
            code="auth.setup_token_invalid", title="Token de configuração inválido", status=401
        )
    user = await _singleton(session)
    if user is not None and user.login_enabled:
        raise DomainError(
            code="auth.already_configured", title="O painel já está configurado", status=409
        )
    async with _committing_failures(session):
        await service.enable_login(session, body.password)
    await _audit(session, request, "auth.setup")
