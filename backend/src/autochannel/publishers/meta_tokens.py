"""Access token do Instagram e do Facebook a partir do cofre (F5-T14).

O cofre guarda, por conta, um JSON `{"access_token": "...", "expires_at": "<ISO UTC>" | null}`:
- Instagram: token de longa duração (cerca de 60 dias), renovado antes de vencer e regravado;
- Facebook: token da Página, que não vence quando vem de um token de usuário de longa duração.
Como no TikTok, a renovação roda sob uma trava por conta (processo único, ADR-011) e o valor novo
é gravado com commit antes de o acesso ser usado. O app Meta (`meta_app`) é do projeto, senão
global; o fluxo de conexão que grava estas credenciais é da Etapa final (F5-T03).
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.publishers.account_ref import TokenAccount
from autochannel.publishers.instagram.auth import (
    AppCredentials,
    LongToken,
    MetaRevokedError,
    needs_renewal,
    renew_long_lived,
)
from autochannel.publishers.youtube.tokens import mark_revoked
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

APP_PROVIDER = "meta_app"
FACEBOOK_LOGIN = "facebook_login_for_business"
_account_locks: dict[uuid.UUID, asyncio.Lock] = {}


def _lock_for(account_id: uuid.UUID) -> asyncio.Lock:
    return _account_locks.setdefault(account_id, asyncio.Lock())


def parse_app_payload(payload: str) -> AppCredentials:
    """App Meta guardado no cofre como JSON: {"app_id", "app_secret"}."""
    try:
        data: dict[str, Any] = json.loads(payload)
        return AppCredentials(str(data["app_id"]), str(data["app_secret"]))
    except (ValueError, KeyError, TypeError) as error:
        raise PermanentError("meta.app_invalid", "credencial do app Meta inválida") from error


def parse_token_payload(payload: str, code: str) -> LongToken | tuple[str, None]:
    """Token da conta. Sem `expires_at`, devolve `(token, None)`: não vence (Página)."""
    try:
        data: dict[str, Any] = json.loads(payload)
        token = str(data["access_token"])
        raw = data.get("expires_at")
    except (ValueError, KeyError, TypeError) as error:
        raise PermanentError(code, "token da conta inválido, reconecte") from error
    if not token:
        raise PermanentError(code, "token da conta vazio, reconecte")
    if raw is None:
        return token, None
    try:
        expires_at = datetime.fromisoformat(str(raw))
    except ValueError as error:
        raise PermanentError(code, "validade do token inválida, reconecte") from error
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return LongToken(access_token=token, expires_at=expires_at)


def dump_token_payload(token: str, expires_at: datetime | None) -> str:
    return json.dumps(
        {"access_token": token, "expires_at": expires_at.isoformat() if expires_at else None}
    )


async def load_app(
    session: AsyncSession, kek: KekProvider, project_id: uuid.UUID
) -> AppCredentials:
    """App Meta do projeto, senão o global; sem nenhum, 409."""
    vault = CredentialService(session, kek)
    for scope in (ScopeRef("project", project_id), ScopeRef("global", None)):
        for view in await vault.list_for(scope):
            if view.provider == APP_PROVIDER:
                return parse_app_payload(await vault.reveal(view.id))
    raise DomainError(
        code="meta.app_not_configured",
        title="App da Meta não configurado",
        status=409,
        detail="Cadastre o app da Meta em Configurações, em Credenciais.",
    )


async def facebook_access_token(
    session: AsyncSession | None,
    kek: KekProvider,
    account: TokenAccount,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> str:
    """Token da Página, como foi gravado na conexão. Só lê o cofre: não há HTTP."""
    if account.credential_id is None:
        raise PermanentError("facebook.no_credential", "conta sem credencial, reconecte")
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        payload = await CredentialService(session, kek).reveal(account.credential_id)
    else:
        async with session_factory() as short:
            payload = await CredentialService(short, kek).reveal(account.credential_id)
    parsed = parse_token_payload(payload, "facebook.token_invalid")
    return parsed[0] if isinstance(parsed, tuple) else parsed.access_token


async def instagram_access_token(
    session: AsyncSession | None,
    kek: KekProvider,
    account: TokenAccount,
    *,
    now: datetime | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> str:
    """Token do Instagram, renovado e regravado quando falta pouco para vencer.

    Com `session_factory`, a leitura do cofre, a renovação (HTTP) e a gravação do token novo usam
    sessões curtas separadas, então o lock de escrita não fica preso durante a rede (F5-T28).
    """
    if account.credential_id is None:
        raise PermanentError("instagram.no_credential", "conta sem credencial, reconecte")
    credential_id = account.credential_id
    clock = now or datetime.now(UTC)
    login_type = str(account.extra.get("login_type", ""))
    async with _lock_for(account.id):
        parsed, app = await _read_for_renewal(
            session, session_factory, kek, account, credential_id, login_type, clock
        )
        if isinstance(parsed, str):
            return parsed
        if parsed.expires_at <= clock:
            await mark_revoked(session, session_factory, account.id)
            raise PermanentError(
                "instagram.token_revoked", "o acesso ao Instagram venceu, reconecte a conta"
            )
        if app is None:
            return parsed.access_token  # longe de vencer: nada a renovar
        try:
            renewed = await renew_long_lived(
                login_type, app=app, token=parsed.access_token, now=clock, transport=transport
            )
        except MetaRevokedError as error:
            await mark_revoked(session, session_factory, account.id)
            raise PermanentError("instagram.token_revoked", str(error)) from error
        payload = dump_token_payload(renewed.access_token, renewed.expires_at)
        await _save_token(session, session_factory, kek, credential_id, payload)
    return renewed.access_token


async def _read_for_renewal(
    session: AsyncSession | None,
    session_factory: async_sessionmaker[AsyncSession] | None,
    kek: KekProvider,
    account: TokenAccount,
    credential_id: uuid.UUID,
    login_type: str,
    clock: datetime,
) -> tuple[LongToken | str, AppCredentials | None]:
    """Lê o token (e o app, se for renovar). Devolve `(texto, None)` quando não vence."""

    async def read(active: AsyncSession) -> tuple[LongToken | str, AppCredentials | None]:
        parsed = parse_token_payload(
            await CredentialService(active, kek).reveal(credential_id), "instagram.token_invalid"
        )
        if isinstance(parsed, tuple):
            return parsed[0], None  # sem validade registrada: usa como está
        if parsed.expires_at <= clock or not needs_renewal(parsed.expires_at, clock):
            return parsed, None
        # Só o login pelo Facebook precisa do app para renovar; o outro usa o próprio token.
        app = (
            await load_app(active, kek, account.project_id)
            if login_type == FACEBOOK_LOGIN
            else AppCredentials("", "")
        )
        return parsed, app

    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        return await read(session)
    async with session_factory() as short:
        return await read(short)


async def _save_token(
    session: AsyncSession | None,
    session_factory: async_sessionmaker[AsyncSession] | None,
    kek: KekProvider,
    credential_id: uuid.UUID,
    payload: str,
) -> None:
    """Grava o token renovado com commit: o novo vale mais que o antigo."""
    if session_factory is None:
        if session is None:
            raise ValueError("sem session_factory, a sessão de quem chama é obrigatória")
        await CredentialService(session, kek).replace(credential_id, payload)
        await session.commit()
        return
    async with session_factory() as short:
        await CredentialService(short, kek).replace(credential_id, payload)
        await short.commit()
