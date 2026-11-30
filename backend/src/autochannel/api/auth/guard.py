"""Exige sessão de login só quando o login está ligado (ADR-012). Desligado: nada muda.

A checagem usa uma sessão curta própria, fechada antes da rota rodar. Usar a sessão da
requisição mantinha uma transação de escrita aberta durante todo o stream SSE e travava o banco.
"""

from typing import Final

from fastapi import Request
from sqlalchemy import select

from autochannel.api.auth.service import is_authenticated
from autochannel.api.security import is_agent_machine_path, is_oauth_callback
from autochannel.db.base import utcnow
from autochannel.db.models.user import User
from autochannel.domain.errors import DomainError

SESSION_COOKIE: Final = "ac_session"
# No painel online o nome leva o prefixo __Host-: exige Secure, Path=/ e sem Domain, o que impede
# outro subdomínio de gravar o cookie (cookie tossing). Ver F6-T05.
SESSION_COOKIE_HYBRID: Final = "__Host-ac_session"


def session_cookie_name(request: Request) -> str:
    """Nome do cookie de sessão conforme o perfil da instância."""
    if request.app.state.deploy_profile == "hybrid":
        return SESSION_COOKIE_HYBRID
    return SESSION_COOKIE


EXEMPT_PATHS: Final = frozenset(
    {
        "/api/v1/session/bootstrap",
        "/api/v1/auth/status",
        "/api/v1/auth/login",
        "/api/v1/auth/recover",
        # Configuração inicial do painel (hybrid): exige o token de configuração (ver v1/auth.py).
        "/api/v1/auth/setup",
        # Retorno do OAuth do YouTube: protegido pelo `state` de uso único (ver oauth/youtube.py).
        "/api/v1/oauth/youtube/callback",
        # Callback do Lambda (F6-T03b): protegido só pelo HMAC (api/render/callback.py).
        "/api/v1/render/callback",
    }
)


async def require_session(request: Request) -> None:
    # Os retornos do OAuth chegam do navegador do sistema, sem o cookie da sessão do app.
    path = request.url.path
    if path in EXEMPT_PATHS or is_oauth_callback(path) or is_agent_machine_path(path):
        return
    hybrid: bool = request.app.state.deploy_profile == "hybrid"
    factory = request.app.state.session_factory
    async with factory() as session:
        user = (
            await session.execute(select(User).where(User.singleton.is_(True)))
        ).scalar_one_or_none()
        if user is None or not user.login_enabled:
            await session.commit()
            if hybrid:
                # Painel online: sem senha definida, nada além do setup é servido (ADR-012).
                raise DomainError(
                    code="auth.setup_required",
                    title="Configure a senha do painel antes de usar",
                    status=401,
                )
            return  # desktop/dev: sem linha de usuário (banco sem migração) ou login desligado
        token = request.cookies.get(session_cookie_name(request))
        authenticated = await is_authenticated(session, token, utcnow(), user.auto_lock_minutes)
        await session.commit()  # fecha a transação antes da rota (inclusive SSE)
    if not authenticated:
        raise DomainError(code="auth.session_required", title="Entre para continuar", status=401)
