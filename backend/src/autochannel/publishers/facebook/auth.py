"""Login e token de Página do Facebook (F5-T07 passo 2).

Publicar na Página exige o **token da Página**, não o do usuário: o login do usuário lista as
Páginas que ele administra (`/me/accounts`), e cada item traz o token da Página escolhida.
Os nomes de escopo e a versão da Graph API são SPIKE (Etapa final, com conta real).
"""

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError

GRAPH_VERSION = "v21.0"  # SPIKE: confirmar a versão atual antes da Etapa final
GRAPH_HOST = "https://graph.facebook.com"
# SPIKE: confirmar na página de permissões da Meta quais escopos a publicação de Reels exige.
SCOPES: tuple[str, ...] = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")
REVOKED_CODE = 190


class PageAccessRevokedError(PermanentError):
    """O token do usuário ou da Página foi recusado: a conta precisa ser reconectada."""

    def __init__(self, message: str = "a Meta recusou o acesso desta conta") -> None:
        super().__init__("facebook.token_revoked", message)


@dataclass(frozen=True)
class PageToken:
    page_id: str
    name: str
    access_token: str = field(repr=False)  # nunca aparece em log ou repr


def build_authorize_url(*, app_id: str, redirect_uri: str, state: str) -> str:
    query = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        "scope": ",".join(SCOPES),
    }
    return f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth?{urlencode(query)}"


async def list_pages(
    user_token: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> list[PageToken]:
    """Lista as Páginas do usuário com o token de cada uma."""
    async with httpx.AsyncClient(
        timeout=30.0, transport=transport, follow_redirects=False
    ) as client:
        try:
            response = await client.get(
                f"{GRAPH_HOST}/{GRAPH_VERSION}/me/accounts",
                params={"fields": "id,name,access_token"},
                headers={"Authorization": f"Bearer {user_token}"},
            )
        except httpx.TransportError as error:
            raise RetryableError("facebook.network", "sem conexão com a Meta") from error
    body = _body(response)
    pages: list[PageToken] = []
    for item in body.get("data", []):
        try:
            pages.append(
                PageToken(
                    page_id=str(item["id"]),
                    name=str(item.get("name", "")),
                    access_token=str(item["access_token"]),
                )
            )
        except (KeyError, TypeError) as error:
            raise PermanentError(
                "facebook.page_response", "resposta de Páginas inesperada"
            ) from error
    return pages


def choose_page(pages: list[PageToken], page_id: str) -> PageToken:
    """Devolve a Página escolhida (com o token dela). Página fora da lista é erro."""
    for page in pages:
        if page.page_id == page_id:
            return page
    raise PermanentError("facebook.page_not_found", "a Página escolhida não está na sua lista")


def _body(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableError("facebook.unavailable", f"Meta indisponível ({response.status_code})")
    try:
        body: dict[str, Any] = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400 or "error" in body:
        code = (body.get("error") or {}).get("code")
        if code == REVOKED_CODE:
            raise PageAccessRevokedError("a Meta recusou o acesso desta conta")
        raise PermanentError("facebook.token_error", f"a Meta recusou ({response.status_code})")
    return body
