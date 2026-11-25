"""OAuth do TikTok (Login Kit, F5-T04 passo 2): autorização com PKCE, troca e renovação.

Fatos conferidos na documentação oficial em 24/11/2026: o access token vale 2 h e o refresh token
180 dias; **cada renovação devolve um refresh token novo** que substitui o anterior (reusar o
antigo quebra as renovações seguintes); a troca do código e a renovação são feitas no servidor,
com o `client_secret`. Os endpoints abaixo seguem a mesma documentação e **devem ser reconfirmados
no console do TikTok** antes do spike do relay (F5-T03); a página de referência não os trouxe.
"""

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError

AUTHORIZE_ENDPOINT = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_ENDPOINT = "https://open.tiktokapis.com/v2/oauth/token/"  # noqa: S105 (URL, não senha)
# Direct Post exige `video.publish`. `video.upload` serve só a rascunhos na caixa de entrada.
SCOPES = ("video.publish",)
PLATFORM = "tiktok"


class TikTokRevokedError(Exception):
    """O refresh token não vale mais (revogado, expirado ou já substituído)."""


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    open_id: str
    expires_in: int
    refresh_expires_in: int
    scope: str


@dataclass(frozen=True)
class ClientCredentials:
    client_key: str
    client_secret: str = field(repr=False)


def parse_client_payload(payload: str) -> ClientCredentials:
    """Credencial do app TikTok guardada no cofre como JSON: {"client_key", "client_secret"}."""
    try:
        data: dict[str, Any] = json.loads(payload)
        return ClientCredentials(str(data["client_key"]), str(data["client_secret"]))
    except (ValueError, KeyError, TypeError) as error:
        raise PermanentError(
            "tiktok.client_invalid", "credencial do app TikTok inválida"
        ) from error


def build_authorize_url(
    *, client_key: str, redirect_uri: str, state: str, code_challenge: str
) -> str:
    query = {
        "client_key": client_key,
        "scope": ",".join(SCOPES),
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTHORIZE_ENDPOINT}?{urlencode(query)}"


def _token_set(body: dict[str, Any]) -> TokenSet:
    try:
        return TokenSet(
            access_token=str(body["access_token"]),
            refresh_token=str(body["refresh_token"]),
            open_id=str(body.get("open_id", "")),
            expires_in=int(body.get("expires_in", 0)),
            refresh_expires_in=int(body.get("refresh_expires_in", 0)),
            scope=str(body.get("scope", "")),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise PermanentError("tiktok.token_response", "resposta de token inesperada") from error


async def _post_token(
    data: dict[str, str], transport: httpx.AsyncBaseTransport | None
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.post(TOKEN_ENDPOINT, data=data)
        except httpx.TransportError as error:
            raise RetryableError("tiktok.network", "sem conexão com o TikTok") from error
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableError("tiktok.unavailable", f"TikTok indisponível ({response.status_code})")
    try:
        body: dict[str, Any] = response.json()
    except ValueError as error:
        raise PermanentError("tiktok.token_response", "resposta de token inválida") from error
    error_code = str(body.get("error") or "")
    if error_code == "invalid_grant":
        raise TikTokRevokedError("o TikTok revogou o acesso desta conta")
    if response.status_code >= 400 or (error_code and error_code != "ok"):
        raise PermanentError(
            "tiktok.token_error", f"TikTok recusou a troca: {error_code or response.status_code}"
        )
    return body


async def exchange_code(
    *,
    client: ClientCredentials,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> TokenSet:
    body = await _post_token(
        {
            "client_key": client.client_key,
            "client_secret": client.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
        transport,
    )
    return _token_set(body)


async def refresh(
    *,
    client: ClientCredentials,
    refresh_token: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> TokenSet:
    """Renova. O refresh token devolvido **substitui** o anterior: quem chama deve gravá-lo."""
    body = await _post_token(
        {
            "client_key": client.client_key,
            "client_secret": client.client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        transport,
    )
    return _token_set(body)
