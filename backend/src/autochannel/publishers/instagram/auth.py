"""Login e token da Meta para o Instagram (F5-T05 passo 1 e 2).

O tipo de login é **parâmetro explícito**, sem padrão: a documentação cita dois caminhos
(Facebook Login for Business e Business Login for Instagram) e só a conta real diz qual funciona
(spike da Etapa final). Enquanto isso, cada caminho tem seus endpoints e os testes cobrem os dois.

Os tokens de longa duração são **trocados**, não renovados por `refresh_token`: a Meta devolve um
token novo antes de o atual vencer. Os endpoints e os nomes de escopo seguem a documentação e
**devem ser reconfirmados** com a conta real (SPIKE, F5-T05); a versão da Graph API também.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError

GRAPH_VERSION = "v21.0"  # SPIKE: confirmar a versão atual antes da Etapa final
LoginType = Literal["facebook_login_for_business", "business_login_for_instagram"]
LOGIN_TYPES: tuple[str, ...] = ("facebook_login_for_business", "business_login_for_instagram")
RENEW_BEFORE = timedelta(days=7)  # renova com folga antes de o token de 60 dias vencer

_FB_SCOPES: tuple[str, ...] = ("instagram_basic", "instagram_content_publish", "pages_show_list")
_IG_SCOPES: tuple[str, ...] = ("instagram_business_basic", "instagram_business_content_publish")


class MetaRevokedError(Exception):
    """O token foi recusado (expirado, revogado ou sem permissão)."""


@dataclass(frozen=True)
class AppCredentials:
    app_id: str
    app_secret: str = field(repr=False)


@dataclass(frozen=True)
class LongToken:
    access_token: str = field(repr=False)
    expires_at: datetime


def _check_login_type(login_type: str) -> LoginType:
    if login_type not in LOGIN_TYPES:
        raise PermanentError("instagram.login_type", f"tipo de login desconhecido: {login_type}")
    return login_type  # type: ignore[return-value]


def build_authorize_url(login_type: str, *, app_id: str, redirect_uri: str, state: str) -> str:
    kind = _check_login_type(login_type)
    if kind == "facebook_login_for_business":
        endpoint = f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
        scopes = _FB_SCOPES
    else:
        endpoint = "https://www.instagram.com/oauth/authorize"
        scopes = _IG_SCOPES
    query = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        "scope": ",".join(scopes),
    }
    return f"{endpoint}?{urlencode(query)}"


def _expires_at(now: datetime, expires_in: int) -> datetime:
    return now + timedelta(seconds=expires_in)


async def _get_json(client: httpx.AsyncClient, url: str, params: dict[str, str]) -> dict[str, Any]:
    try:
        response = await client.post(url, data=params)  # POST: segredo fora da URL e do log
    except httpx.TransportError as error:
        raise RetryableError("instagram.network", "sem conexão com a Meta") from error
    if response.status_code >= 500:
        raise RetryableError("instagram.unavailable", f"Meta indisponível ({response.status_code})")
    body: dict[str, Any] = response.json()
    if response.status_code >= 400 or "error" in body:
        code = (body.get("error") or {}).get("code")
        if code in (190,):
            raise MetaRevokedError("a Meta recusou o acesso desta conta")
        raise PermanentError(
            "instagram.token_error", f"a Meta recusou a troca ({response.status_code})"
        )
    return body


async def exchange_long_lived(
    login_type: str,
    *,
    app: AppCredentials,
    short_token: str,
    now: datetime,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LongToken:
    """Troca o token de curta duração pelo de longa duração (cerca de 60 dias)."""
    kind = _check_login_type(login_type)
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        if kind == "facebook_login_for_business":
            body = await _get_json(
                client,
                f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token",
                {
                    "grant_type": "fb_exchange_token",
                    "client_id": app.app_id,
                    "client_secret": app.app_secret,
                    "fb_exchange_token": short_token,
                },
            )
        else:
            body = await _get_json(
                client,
                "https://graph.instagram.com/access_token",
                {
                    "grant_type": "ig_exchange_token",
                    "client_secret": app.app_secret,
                    "access_token": short_token,
                },
            )
    return _long_token(body, now)


async def renew_long_lived(
    login_type: str,
    *,
    app: AppCredentials,
    token: str,
    now: datetime,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LongToken:
    """Renova um token de longa duração ainda válido. Vale antes de vencer."""
    kind = _check_login_type(login_type)
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        if kind == "facebook_login_for_business":
            body = await _get_json(
                client,
                f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token",
                {
                    "grant_type": "fb_exchange_token",
                    "client_id": app.app_id,
                    "client_secret": app.app_secret,
                    "fb_exchange_token": token,
                },
            )
        else:
            body = await _get_json(
                client,
                "https://graph.instagram.com/refresh_access_token",
                {"grant_type": "ig_refresh_token", "access_token": token},
            )
    return _long_token(body, now)


def _long_token(body: dict[str, Any], now: datetime) -> LongToken:
    try:
        return LongToken(
            access_token=str(body["access_token"]),
            expires_at=_expires_at(now, int(body.get("expires_in", 60 * 24 * 3600))),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise PermanentError("instagram.token_response", "resposta de token inesperada") from error


def needs_renewal(expires_at: datetime, now: datetime) -> bool:
    return expires_at - now <= RENEW_BEFORE
