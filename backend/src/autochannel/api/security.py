"""Segurança da API local (ADR-012): Host, Origin, token por instância e cabeçalhos."""

import hmac
import os
import re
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
TOKEN_EXEMPT_PATHS: Final = frozenset(
    {
        "/healthz",
        "/api/v1/session/bootstrap",
        OAUTH_CALLBACK_PATH,
        # Callback do Lambda (F6-T03b): autentica só pelo HMAC com o segredo global.
        "/api/v1/render/callback",
    }
)
# Callback genérico das redes sem o YouTube (ADR-013, F5-T03): a mesma regra de isenção e de log.
RELAY_CALLBACK_RE: Final = re.compile(r"^/api/v1/oauth/(?:tiktok|instagram|facebook|x)/callback\Z")


# Rotas de máquina dos agentes de render (F6-T01a/T01b): autenticam pelo token do agente, não pelo
# da instância nem pela sessão. Comparação exata do caminho (sem prefixo solto: `leasex` não entra).
# `complete` e `fail` também: autenticam pelo token do agente e pela assinatura HMAC dentro da rota.
AGENT_MACHINE_RE: Final = re.compile(
    r"^/api/v1/agents/(?:lease|jobs/[^/]+/(?:heartbeat|complete|fail))\Z"
)


def is_agent_machine_path(path: str) -> bool:
    return AGENT_MACHINE_RE.match(path) is not None


def is_oauth_callback(path: str) -> bool:
    """Rotas de retorno do OAuth (YouTube e relay), que chegam sem o token da instância."""
    return path == OAUTH_CALLBACK_PATH or RELAY_CALLBACK_RE.match(path) is not None


SECURITY_HEADERS: Final = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
)


@dataclass(frozen=True)
class SecuritySettings:
    """Configuração de segurança de uma instância (token novo a cada início).

    `require_token` é falso só no perfil `hybrid` (F6-T05): o navegador do painel não recebe o
    token da instância, então a barreira é o login. Host e Origin continuam valendo.
    """

    token: str
    port: int
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    require_token: bool = True


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


INSTANCE_TOKEN_ENV: Final = "AUTOCHANNEL_INSTANCE_TOKEN"  # noqa: S105 (nome da variável, não segredo)
MIN_DESKTOP_TOKEN_LENGTH: Final = 32
# Rótulo DNS (letras minúsculas, dígitos e hífen, sem começar/terminar em hífen), com pontos.
PUBLIC_HOST_RE: Final = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)


def _public_host(raw: str) -> str:
    """`AUTOCHANNEL_PUBLIC_HOST` é só o nome do host: sem esquema, porta, caminho nem maiúsculas."""
    host = raw.strip()
    if not PUBLIC_HOST_RE.match(host) or len(host) > 253:
        raise SystemExit(
            "AUTOCHANNEL_PUBLIC_HOST precisa ser só o nome do host, por exemplo "
            "painel.exemplo.com ou 203-0-113-7.sslip.io (sem https://, porta ou caminho)."
        )
    return host


def build_security_settings(
    port: int,
    extra_hosts: str = "",
    dev_origins: str = "",
    deploy_profile: str = "dev",
    instance_token: str | None = None,
    public_host: str = "",
) -> SecuritySettings:
    """Define o token da instância e as allowlists de Host e Origin.

    O token vem de `AUTOCHANNEL_INSTANCE_TOKEN` (o Electron o gera e entrega) ou é gerado
    agora. Fora do perfil dev, um token entregue por variável precisa ter ao menos 32 caracteres.

    No perfil `hybrid` (F6-T05) a instância atende só o domínio público, por HTTPS, e não exige o
    token: as listas de Host e Origin vêm de `public_host`, e as extras de desenvolvimento são
    ignoradas.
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
    if deploy_profile == "hybrid":
        host = _public_host(public_host)
        return SecuritySettings(
            token=token,
            port=port,
            allowed_hosts=(host,),
            allowed_origins=(f"https://{host}",),
            require_token=False,
        )
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}", *_split_csv(extra_hosts))
    origins = (
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
        *_split_csv(dev_origins),
    )
    return SecuritySettings(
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

        # 3) Token da instância, exceto nas rotas isentas (e no perfil hybrid, ver `require_token`).
        if (
            self.cfg.require_token
            and path not in TOKEN_EXEMPT_PATHS
            and not is_oauth_callback(path)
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
    """Retorno do OAuth (YouTube e relay): GET de navegação, sem Origin (ver oauth/)."""
    if not is_oauth_callback(scope["path"]) or scope["method"] != "GET":
        return False
    headers = Headers(scope=scope)
    return headers.get("sec-fetch-mode") == "navigate" and headers.get("origin") is None
