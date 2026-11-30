"""Regras do login opcional (ADR-012). Todas as funções recebem `now` para o teste fixar a data.

O argon2 é caro de propósito: roda em thread (`asyncio.to_thread`) para não parar o event loop.
"""

import asyncio
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.auth.passwords import (
    MIN_HYBRID_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    generate_recovery_code,
    hash_password,
    hash_recovery_code,
    validate_password,
    verify_password,
    verify_recovery_code,
)
from autochannel.db.models.session import AuthSession
from autochannel.db.models.user import User
from autochannel.domain.errors import DomainError

SESSION_LIFETIME = timedelta(days=30)  # validade absoluta; a inatividade vem de auto_lock_minutes
FREE_FAILURES = 3  # as 3 primeiras falhas não bloqueiam
MAX_LOCK_SECONDS = 900  # teto de 15 min


def _aware(value: datetime) -> datetime:
    """SQLite devolve datetimes sem fuso; tratamos todos como UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def lock_seconds(failures: int) -> int:
    """Da 4ª falha em diante: 5, 10, 20 … segundos, até 15 min."""
    if failures <= FREE_FAILURES:
        return 0
    exponent = failures - FREE_FAILURES - 1
    return min(5 * (1 << exponent), MAX_LOCK_SECONDS)


async def _user(session: AsyncSession) -> User:
    user = (await session.execute(select(User).where(User.singleton.is_(True)))).scalar_one()
    return user


async def _revoke_all(session: AsyncSession) -> None:
    await session.execute(delete(AuthSession))
    await session.flush()


def _ensure_not_locked(user: User, now: datetime) -> None:
    if user.locked_until is not None:
        remaining = (_aware(user.locked_until) - now).total_seconds()
        if remaining > 0:
            raise DomainError(
                code="auth.locked",
                title="Muitas tentativas. Aguarde antes de tentar de novo.",
                status=429,
                retry_after=int(remaining) + 1,
            )


def _register_failure(user: User, now: datetime) -> None:
    user.failed_attempts += 1
    seconds = lock_seconds(user.failed_attempts)
    user.locked_until = now + timedelta(seconds=seconds) if seconds else None


def _require_enabled(user: User) -> None:
    if not user.login_enabled:
        raise DomainError(code="auth.not_enabled", title="O login não está ligado", status=409)


async def _require_password(user: User, password: str, now: datetime) -> None:
    """Confere a senha com a mesma espera progressiva do login. A falha fica gravada: quem
    chama precisa dar commit antes de propagar o erro (ver api/v1/auth.py)."""
    _ensure_not_locked(user, now)
    if user.password_hash is None or not await asyncio.to_thread(
        verify_password, user.password_hash, password
    ):
        _register_failure(user, now)
        raise DomainError(code="auth.invalid_password", title="Senha incorreta", status=401)
    user.failed_attempts = 0
    user.locked_until = None


async def enable_login(
    session: AsyncSession, password: str, min_length: int = MIN_PASSWORD_LENGTH
) -> str:
    """Liga o login. O código de recuperação volta uma única vez."""
    user = await _user(session)
    if user.login_enabled:
        raise DomainError(code="auth.already_enabled", title="O login já está ligado", status=409)
    validate_password(password, min_length)
    code = generate_recovery_code()
    user.password_hash = await asyncio.to_thread(hash_password, password)
    user.recovery_code_hash = await asyncio.to_thread(hash_recovery_code, code)
    user.login_enabled = True
    user.failed_attempts = 0
    user.locked_until = None
    await session.flush()
    return code


async def disable_login(session: AsyncSession, password: str, now: datetime) -> None:
    user = await _user(session)
    _require_enabled(user)
    await _require_password(user, password, now)
    user.login_enabled = False
    user.password_hash = None
    user.recovery_code_hash = None
    user.failed_attempts = 0
    user.locked_until = None
    await _revoke_all(session)


async def change_password(
    session: AsyncSession,
    old: str,
    new: str,
    now: datetime,
    min_length: int = MIN_PASSWORD_LENGTH,
) -> None:
    user = await _user(session)
    _require_enabled(user)
    await _require_password(user, old, now)
    validate_password(new, min_length)
    user.password_hash = await asyncio.to_thread(hash_password, new)
    user.password_changed_at = now
    # Troca de senha derruba todas as sessões; quem trocou abre uma nova (ver router).
    await _revoke_all(session)


async def regenerate_recovery_code(session: AsyncSession, password: str, now: datetime) -> str:
    user = await _user(session)
    _require_enabled(user)
    await _require_password(user, password, now)
    code = generate_recovery_code()
    user.recovery_code_hash = await asyncio.to_thread(hash_recovery_code, code)
    await session.flush()
    return code


async def login(session: AsyncSession, password: str, now: datetime) -> str:
    """Devolve o token de sessão (guarda-se só o hash). Aplica a espera progressiva."""
    user = await _user(session)
    _require_enabled(user)
    await _require_password(user, password, now)
    token = secrets.token_urlsafe(32)
    session.add(
        AuthSession(
            token_hash=_token_hash(token),
            created_at=now,
            last_seen_at=now,
            expires_at=now + SESSION_LIFETIME,
            revoked_at=None,
        )
    )
    await session.flush()
    return token


async def setup_hybrid(
    session: AsyncSession,
    *,
    expected_token: str,
    given_token: str,
    password: str,
    now: datetime,
) -> str:
    """Primeira senha do painel online (F6-T05). Uso único: depois disso responde 409.

    O token de configuração vem do SSM no boot e é comparado em tempo constante. Errar o token
    conta como falha de login (mesma espera progressiva). Devolve o código de recuperação.
    """
    user = await _user(session)
    if user.login_enabled:
        raise DomainError(code="auth.already_enabled", title="O login já está ligado", status=409)
    if not expected_token:
        raise DomainError(
            code="auth.setup_unavailable",
            title="Configuração inicial indisponível: falta o token de configuração",
            status=503,
        )
    _ensure_not_locked(user, now)
    if not hmac.compare_digest(given_token.encode("utf-8"), expected_token.encode("utf-8")):
        _register_failure(user, now)
        raise DomainError(code="auth.invalid_setup_token", title="Token inválido", status=401)
    return await enable_login(session, password, min_length=MIN_HYBRID_PASSWORD_LENGTH)


async def unlock_password_lock(session: AsyncSession) -> None:
    """Zera só o bloqueio por tentativas (uso local, pelo CLI). Não mexe em login nem sessões.

    É a saída de quem ficou bloqueado por um atacante no painel online: o código de recuperação
    continua sujeito à mesma espera, então a saída real é o acesso local (SSM) à instância.
    """
    user = await _user(session)
    user.failed_attempts = 0
    user.locked_until = None
    await session.flush()


async def recover_hybrid(session: AsyncSession, code: str, new_password: str, now: datetime) -> str:
    """No painel online o código troca a senha e não desliga o login (F6-T05).

    Derruba as sessões, gera um código novo (o antigo deixa de valer) e devolve o novo.
    """
    user = await _user(session)
    _require_enabled(user)
    _ensure_not_locked(user, now)
    if user.recovery_code_hash is None or not await asyncio.to_thread(
        verify_recovery_code, user.recovery_code_hash, code
    ):
        _register_failure(user, now)
        raise DomainError(
            code="auth.invalid_recovery_code",
            title="Código de recuperação inválido",
            status=401,
        )
    validate_password(new_password, MIN_HYBRID_PASSWORD_LENGTH)
    user.password_hash = await asyncio.to_thread(hash_password, new_password)
    user.password_changed_at = now
    new_code = generate_recovery_code()
    user.recovery_code_hash = await asyncio.to_thread(hash_recovery_code, new_code)
    user.failed_attempts = 0
    user.locked_until = None
    await _revoke_all(session)
    return new_code


async def recover(session: AsyncSession, code: str, now: datetime) -> None:
    """Desliga o login com o código de recuperação, que deixa de valer."""
    user = await _user(session)
    _require_enabled(user)
    _ensure_not_locked(user, now)
    if user.recovery_code_hash is None or not await asyncio.to_thread(
        verify_recovery_code, user.recovery_code_hash, code
    ):
        _register_failure(user, now)
        raise DomainError(
            code="auth.invalid_recovery_code",
            title="Código de recuperação inválido",
            status=401,
        )
    user.login_enabled = False
    user.password_hash = None
    user.recovery_code_hash = None
    user.failed_attempts = 0
    user.locked_until = None
    await _revoke_all(session)


async def reset_login(session: AsyncSession) -> None:
    """Uso local (`autochannel reset-login`): desliga o login sem senha, para quem perdeu tudo."""
    user = await _user(session)
    user.login_enabled = False
    user.password_hash = None
    user.recovery_code_hash = None
    user.failed_attempts = 0
    user.locked_until = None
    await _revoke_all(session)


async def logout(session: AsyncSession, token: str, now: datetime) -> None:
    row = await _find_session(session, token)
    if row is not None:
        row.revoked_at = now
        await session.flush()


async def is_authenticated(
    session: AsyncSession,
    token: str | None,
    now: datetime,
    auto_lock_minutes: int,
    *,
    touch: bool = True,
) -> bool:
    """Válida o token: não revogado, dentro da validade e sem inatividade longa."""
    if not token:
        return False
    row = await _find_session(session, token)
    if row is None or row.revoked_at is not None:
        return False
    if _aware(row.expires_at) <= now:
        return False
    if now - _aware(row.last_seen_at) > timedelta(minutes=auto_lock_minutes):
        return False
    if touch:  # touch=False só consulta (ex.: /auth/status), sem renovar a inatividade
        row.last_seen_at = now
        await session.flush()
    return True


async def _find_session(session: AsyncSession, token: str) -> AuthSession | None:
    return (
        await session.execute(
            select(AuthSession).where(AuthSession.token_hash == _token_hash(token))
        )
    ).scalar_one_or_none()
