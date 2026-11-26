"""Segurança da API local (ADR-012): Host, Origin, token por instância e cabeçalhos."""

import hmac
import os
import secrets
from dataclasses import dataclass
from typing import Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from autochannel.api.errors import problem_json

COOKIE_NAME: Final = "ac_token"
# O retorno do OAuth do YouTube chega ao navegador do sistema, sem o token da instância.
# A segurança dessa rota é o `state` de uso único e o PKCE (ver api/oauth/youtube.py).
OAUTH_CALLBACK_PATH: Final = "/api/v1/oauth/youtube/callback"
# Callback do Lambda (F6-T03b): protegido só por HMAC com o segredo do Lambda, sem sessão.
LAMBDA_CALLBACK_PATH: Final = "/api/v1/render/callback"
TOKEN_EXEMPT_PATHS: Final = frozenset(
    {
        "/healthz",
        "/api/v1/session/bootstrap",
        OAUTH_CALLBACK_PATH,
        LAMBDA_CALLBACK_PATH,
        "/api/v1/auth/setup",
    }
)
# Rotas de máquina dos agentes (F6-T01a): autenticação própria (token de agente), sem token de
# instância nem sessão. Lease é a rota inteira (não é prefixo); jobs/ é prefixo.
AGENT_MACHINE_PATHS: Final = frozenset({"/api/v1/agents/lease"})
AGENT_MACHINE_PREFIXES: Final = ("/api/v1/agents/jobs/",)


def is_agent_machine_path(path: str) -> bool:
    return path in AGENT_MACHINE_PATHS or path.startswith(AGENT_MACHINE_PREFIXES)


SECURITY_HEADERS: Final = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
)


@dataclass(frozen=True)
class SecuritySettings:
    """Configuração de segurança de uma instância (token novo a cada início)."""

    token: str
    port: int
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    # No hybrid o navegador não recebe o token da instância: a barreira é o login (F6-T05).
    require_instance_token: bool = True


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


INSTANCE_TOKEN_ENV: Final = "AUTOCHANNEL_INSTANCE_TOKEN"  # noqa: S105 (nome da variável, não segredo)
MIN_DESKTOP_TOKEN_LENGTH: Final = 32


def build_security_settings(
    port: int,
    extra_hosts: str = "",
    dev_origins: str = "",
    deploy_profile: str = "dev",
    instance_token: str | None = None,
) -> SecuritySettings:
    """Define o token da instância e as allowlists de Host e Origin.

    O token vem de `AUTOCHANNEL_INSTANCE_TOKEN` (o Electron o gera e entrega) ou é gerado
    agora. Fora do perfil dev, um token entregue por variável precisa ter ao menos 32 caracteres.
    """
    supplied = os.environ.get(INSTANCE_TOKEN_ENV, "") if instance_token is None else instance_token
    if supplied:
        if deploy_profile != "dev" and len(supplied) < MIN_DESKTOP_TOKEN_LENGTH:
            raise SystemExit(
                f"{INSTANCE_TOKEN_ENV} precisa ter pelo menos {MIN_DESKTOP_TOKEN_LENGTH} "
                "caracteres fora do perfil dev."
            )
        token = supplied
    else:
        token = secrets.token_urlsafe(32)
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}", *_split_csv(extra_hosts))
    origins = (
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
        *_split_csv(dev_origins),
    )
    hybrid = deploy_profile == "hybrid"
    if hybrid:
        public_host = os.environ.get("AUTOCHANNEL_PUBLIC_HOST", "").strip().lower()
        if public_host:
            hosts = (*hosts, public_host)
            origins = (*origins, f"https://{public_host}")
    return SecuritySettings(
        require_instance_token=not hybrid,
        token=token,
        port=port,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def _presented_tokens(scope: Scope) -> list[str]:
    """Tokens apresentados: o do cookie `ac_token` e o do cabeçalho `Authorization: Bearer`.

    Valem de forma independente: um cookie velho não pode anular um Bearer correto.
    """
    tokens: list[str] = []
    cookie = HTTPConnection(scope).cookies.get(COOKIE_NAME)
    if cookie is not None:
        tokens.append(cookie)
    authorization = Headers(scope=scope).get("authorization", "")
    if authorization.startswith("Bearer "):
        tokens.append(authorization[len("Bearer ") :])
    return tokens


class LocalSecurityMiddleware:
    """Middleware ASGI puro (não `BaseHTTPMiddleware`, que atrapalha SSE)."""

    def __init__(self, app: ASGIApp, cfg: SecuritySettings) -> None:
        self.app = app
        self.cfg = cfg

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            # Nenhuma rota WebSocket fica sem as mesmas checagens (fecha com 1008).
            if self._reject(scope) is not None:
                await receive()  # websocket.connect
                await send({"type": "websocket.close", "code": 1008})
                return
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS:
                    if name not in headers:
                        headers.append(name, value)
            await send(message)

        rejection = self._reject(scope)
        if rejection is not None:
            await rejection(scope, receive, send_with_security_headers)
            return
        await self.app(scope, receive, send_with_security_headers)

    def _reject(self, scope: Scope) -> JSONResponse | None:
        path: str = scope["path"]
        headers = Headers(scope=scope)

        # 1) Host na allowlist (anti DNS rebinding).
        host = headers.get("host", "").lower()
        if host not in self.cfg.allowed_hosts:
            return problem_json(path, 400, "Host não permitido", "security.invalid_host")

        # 2) Origin, quando enviado, em qualquer método e caminho (anti CSRF e SSE hostil).
        #    Sem Origin: cliente que não é navegador, que ainda precisa do token.
        origin = headers.get("origin")
        if origin is not None and origin not in self.cfg.allowed_origins:
            return problem_json(path, 403, "Origem não permitida", "security.invalid_origin")
        # Defesa extra: o navegador marca requisições vindas de outro site. O retorno do Google
        # chega por redirecionamento de outro site; só essa navegação do callback é aceita.
        if headers.get("sec-fetch-site") == "cross-site" and not _is_oauth_return(scope):
            return problem_json(path, 403, "Origem não permitida", "security.invalid_origin")

        # 3) Token da instância, exceto nas rotas isentas.
        if (
            self.cfg.require_instance_token
            and path not in TOKEN_EXEMPT_PATHS
            and not is_agent_machine_path(path)
        ):
            presented = _presented_tokens(scope)
            if not presented:
                return problem_json(path, 401, "Token ausente", "security.missing_token")
            expected = self.cfg.token.encode()
            if not any(hmac.compare_digest(token.encode(), expected) for token in presented):
                return problem_json(path, 401, "Token inválido", "security.invalid_token")
        return None


def _is_oauth_return(scope: Scope) -> bool:
    """Retorno do OAuth do YouTube: GET de navegação, sem Origin (ver oauth/youtube.py)."""
    if scope["path"] != OAUTH_CALLBACK_PATH or scope["method"] != "GET":
        return False
    headers = Headers(scope=scope)
    return headers.get("sec-fetch-mode") == "navigate" and headers.get("origin") is None
