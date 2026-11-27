"""Endpoints do login opcional (`/api/v1/auth/*`, ADR-012)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.auth import service
from autochannel.api.auth.guard import session_cookie_name
from autochannel.api.auth.passwords import MIN_HYBRID_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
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
    # Obrigatória só no painel online (hybrid): o código troca a senha em vez de desligar o login.
    new_password: str | None = Field(default=None, min_length=1, max_length=256)


class SetupIn(BaseModel):
    setup_token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=256)


class RecoveryCodeOut(BaseModel):
    recovery_code: str


class AuthStatusOut(BaseModel):
    login_enabled: bool
    authenticated: bool


HYBRID_LOGIN_CODE = "auth.login_required_in_hybrid"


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
    hybrid: bool = request.app.state.deploy_profile == "hybrid"
    return hybrid


def _set_session_cookie(response: Response, token: str, *, name: str, secure: bool) -> None:
    # No painel online o cookie só viaja por HTTPS (o Caddy termina o TLS, ADR-012/F6-T05).
    response.set_cookie(
        key=name,
        value=token,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )


def _no_store(response: Response) -> None:
    """Respostas com código de recuperação não podem ir para cache do navegador ou proxy."""
    response.headers["Cache-Control"] = "no-store"


@router.get("/status", response_model=AuthStatusOut)
async def auth_status(request: Request, session: SessionDep) -> AuthStatusOut:
    """Só consulta: não renova a inatividade da sessão."""
    user = await _singleton(session)
    if user is None or not user.login_enabled:
        # No painel online, sem senha definida ninguém está autenticado (F6-T05).
        return AuthStatusOut(login_enabled=False, authenticated=not _is_hybrid(request))
    authenticated = await service.is_authenticated(
        session,
        request.cookies.get(session_cookie_name(request)),
        utcnow(),
        user.auto_lock_minutes,
        touch=False,
    )
    return AuthStatusOut(login_enabled=True, authenticated=authenticated)


@router.post("/login", status_code=204)
async def login(
    body: PasswordIn, request: Request, session: SessionDep, response: Response
) -> None:
    async with _committing_failures(session):
        token = await service.login(session, body.password, utcnow())
    _set_session_cookie(
        response, token, name=session_cookie_name(request), secure=_is_hybrid(request)
    )


@router.post("/logout", status_code=204)
async def logout(request: Request, session: SessionDep, response: Response) -> None:
    token = request.cookies.get(session_cookie_name(request))
    if token:
        await service.logout(session, token, utcnow())
    response.delete_cookie(session_cookie_name(request), path="/", secure=_is_hybrid(request))


@router.post("/setup", response_model=RecoveryCodeOut)
async def setup(
    body: SetupIn, session: SessionDep, request: Request, response: Response
) -> RecoveryCodeOut:
    """Primeira senha do painel online (F6-T05). Só existe no `hybrid`, uso único.

    Devolve o código de recuperação e abre a sessão de quem configurou. O código aparece só
    nesta resposta (ADR-012): quem configura precisa guardá-lo.
    """
    if not _is_hybrid(request):
        raise DomainError(
            code="auth.setup_not_available",
            title="A configuração inicial só existe no painel online",
            status=404,
        )
    async with _committing_failures(session):
        code = await service.setup_hybrid(
            session,
            expected_token=request.app.state.setup_token,
            given_token=body.setup_token,
            password=body.password,
            now=utcnow(),
        )
    token = await service.login(session, body.password, utcnow())
    _set_session_cookie(response, token, name=session_cookie_name(request), secure=True)
    _no_store(response)
    await _audit(session, request, "auth.setup")
    return RecoveryCodeOut(recovery_code=code)


@router.post("/enable", response_model=RecoveryCodeOut)
async def enable(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> RecoveryCodeOut:
    """Liga o login e já abre a sessão de quem acabou de digitar a senha."""
    if _is_hybrid(request):
        # No painel online o login já é obrigatório (ADR-012): não há o que ligar.
        raise DomainError(
            code=HYBRID_LOGIN_CODE,
            title="No painel online o login é obrigatório",
            status=409,
        )
    code = await service.enable_login(session, body.password)
    token = await service.login(session, body.password, utcnow())
    _set_session_cookie(response, token, name=session_cookie_name(request), secure=False)
    await _audit(session, request, "auth.enable")
    return RecoveryCodeOut(recovery_code=code)


@router.post("/disable", status_code=204)
async def disable(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> None:
    if _is_hybrid(request):
        raise DomainError(
            code=HYBRID_LOGIN_CODE,
            title="No painel online o login é obrigatório e não pode ser desligado",
            status=403,
        )
    async with _committing_failures(session):
        await service.disable_login(session, body.password, utcnow())
    await _audit(session, request, "auth.disable")
    response.delete_cookie(session_cookie_name(request), path="/", secure=_is_hybrid(request))


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn, session: SessionDep, request: Request, response: Response
) -> None:
    """Troca a senha, derruba as outras sessões e abre uma nova para quem trocou."""
    now = utcnow()
    hybrid = _is_hybrid(request)
    min_length = MIN_HYBRID_PASSWORD_LENGTH if hybrid else MIN_PASSWORD_LENGTH
    async with _committing_failures(session):
        await service.change_password(
            session, body.old_password, body.new_password, now, min_length=min_length
        )
    token = await service.login(session, body.new_password, now)
    _set_session_cookie(response, token, name=session_cookie_name(request), secure=hybrid)
    await _audit(session, request, "auth.change_password")


@router.post("/recovery-code", response_model=RecoveryCodeOut)
async def regenerate_recovery_code(
    body: PasswordIn, session: SessionDep, request: Request, response: Response
) -> RecoveryCodeOut:
    async with _committing_failures(session):
        code = await service.regenerate_recovery_code(session, body.password, utcnow())
    _no_store(response)
    await _audit(session, request, "auth.recovery_code_regenerated")
    return RecoveryCodeOut(recovery_code=code)


@router.post("/recover", status_code=204, response_model=None)
async def recover(
    body: RecoverIn, session: SessionDep, request: Request
) -> Response | JSONResponse:
    """Desktop: desliga o login com o código (204). Painel online: troca a senha e devolve um
    código novo (200), sem desligar o login (F6-T05)."""
    if not _is_hybrid(request):
        async with _committing_failures(session):
            await service.recover(session, body.code, utcnow())
        await _audit(session, request, "auth.recover")
        return Response(status_code=204)
    if body.new_password is None:
        raise DomainError(
            code="auth.new_password_required",
            title="Informe a nova senha",
            status=422,
        )
    async with _committing_failures(session):
        code = await service.recover_hybrid(session, body.code, body.new_password, utcnow())
    await _audit(session, request, "auth.recover")
    return JSONResponse(
        RecoveryCodeOut(recovery_code=code).model_dump(),
        status_code=200,
        headers={"Cache-Control": "no-store"},
    )
