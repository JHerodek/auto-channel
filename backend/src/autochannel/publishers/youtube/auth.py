"""OAuth do YouTube para app instalado (loopback + PKCE), conforme ADR-013.

Escopos pedidos de uma vez na primeira conexão: upload, comentários, analytics e receita (o
painel de receita da F4 não pede reconsentimento depois). Os endpoints e os parâmetros seguem a
documentação do Google (OAuth 2.0 para apps instalados). Testes usam um Google simulado.
"""

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
import structlog

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"  # noqa: S105 (URL pública, não é segredo)
# Revogação (https://developers.google.com/identity/protocols/oauth2/native-app, "Token
# revocation"): POST com o parâmetro `token` (access ou refresh); 200 = revogado, 400 = erro.
REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
CHANNELS_ENDPOINT = "https://www.googleapis.com/youtube/v3/channels"
# Escopos da primeira conexão: upload, comentários e analytics. O monetário só é pedido quando o
# usuário ativa o painel de receita (autorização incremental, ver `REVENUE_SCOPES`).
SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
REVENUE_SCOPE = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
# Pedido da ativação da receita: os escopos da conexão inicial mais o monetário.
REVENUE_SCOPES: tuple[str, ...] = (*SCOPES, REVENUE_SCOPE)
KNOWN_SCOPES: frozenset[str] = frozenset((*REVENUE_SCOPES,))


logger = structlog.get_logger()


class TokenRevoker(Protocol):
    """Porta de revogação de token no Google; os testes injetam um fake."""

    async def revoke(self, token: str) -> bool:
        """True se o Google confirmou a revogação (HTTP 200)."""
        ...


class GoogleTokenRevoker:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def revoke(self, token: str) -> bool:
        # O token vai no corpo do formulário (não na URL), para não aparecer em logs.
        async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
            response = await client.post(
                REVOKE_ENDPOINT,
                data={"token": token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        return response.status_code == 200


async def revoke_quietly(revoker: TokenRevoker, token: str) -> bool:
    """Revoga no Google sem nunca falhar: erro de rede ou resposta != 200 só é registrado.

    A desconexão local não pode depender do Google estar acessível.
    """
    try:
        revoked = await revoker.revoke(token)
    except Exception as error:
        logger.warning("oauth.youtube.revoke_failed", error_type=type(error).__name__)
        return False
    if not revoked:
        logger.warning("oauth.youtube.revoke_rejected")
    return revoked


@dataclass(frozen=True)
class PkcePair:
    verifier: str
    challenge: str


def challenge_of(verifier: str) -> str:
    """Challenge S256 do verifier (RFC 7636): base64url do SHA-256, sem preenchimento."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_pkce() -> PkcePair:
    """Verifier aleatório de 128 caracteres e o challenge correspondente."""
    verifier = secrets.token_urlsafe(96)[:128]
    return PkcePair(verifier, challenge_of(verifier))


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: tuple[str, ...] = SCOPES,
    include_granted_scopes: bool = False,
) -> str:
    """URL de consentimento. `include_granted_scopes` só vale no fluxo incremental (ativar receita):
    a conexão inicial não o usa, então o Google pede exatamente `SCOPES`."""
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",  # devolve refresh token
        "prompt": "consent",  # garante o refresh token mesmo em reconexão
    }
    if include_granted_scopes:
        params["include_granted_scopes"] = "true"
    return f"{AUTH_ENDPOINT}?{urlencode(params)}"


def granted_scopes(scope_field: str) -> tuple[str, ...]:
    """Escopos conhecidos que o Google devolveu no campo `scope` da troca de código.

    Sem nenhum escopo conhecido na resposta devolve `()`: nunca registra escopos que o Google não
    confirmou (o `SCOPES` pedido não prova o que foi concedido).
    """
    return tuple(item for item in scope_field.split() if item in KNOWN_SCOPES)


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    scope: str


def _raise_for(response: httpx.Response) -> None:
    if response.status_code == 429:
        raise RateLimitedError(None)
    if response.status_code in (400, 401, 403):
        raise ProviderAuthError(str(response.status_code))
    if response.status_code >= 500:
        raise ProviderUnavailableError(str(response.status_code))
    response.raise_for_status()


async def exchange_code(
    *,
    client_id: str,
    client_secret: str | None,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> TokenSet:
    data = {
        "client_id": client_id,
        "code": code,
        "code_verifier": code_verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }
    if client_secret:  # opcional em app instalado; o Google aceita com ou sem
        data["client_secret"] = client_secret
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.post(TOKEN_ENDPOINT, data=data)
        except httpx.TransportError as error:
            raise ProviderUnavailableError(str(error)) from error
    _raise_for(response)
    try:
        body: dict[str, Any] = response.json()
        refresh = body.get("refresh_token")
        access = str(body["access_token"])
    except (ValueError, KeyError, TypeError) as error:
        raise ProviderAuthError("resposta inesperada do Google") from error
    if not refresh:
        # Sem refresh token a conexão não serve: a conta sairia do ar em 1 hora.
        raise ProviderAuthError("sem refresh_token na resposta")
    return TokenSet(access, str(refresh), str(body.get("scope", "")))


async def fetch_own_channel(
    access_token: str, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[str, str]:
    """(id, título) do canal autenticado."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.get(
                CHANNELS_ENDPOINT,
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except httpx.TransportError as error:
            raise ProviderUnavailableError(str(error)) from error
    _raise_for(response)
    try:
        items = response.json().get("items") or []
        if not items:
            raise ProviderAuthError("a conta não tem canal do YouTube")
        first = items[0]
        return str(first["id"]), str(first.get("snippet", {}).get("title", ""))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ProviderAuthError("resposta inesperada do Google") from error


def client_secret_payload(client_id: str, client_secret: str) -> str:
    """Formato guardado no cofre para o cliente OAuth do projeto."""
    return json.dumps({"client_id": client_id, "client_secret": client_secret})


def parse_client_payload(payload: str) -> tuple[str, str | None]:
    data = json.loads(payload)
    return str(data["client_id"]), (
        str(data["client_secret"]) if data.get("client_secret") else None
    )
