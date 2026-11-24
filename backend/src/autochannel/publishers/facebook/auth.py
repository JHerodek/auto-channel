"""Login do Facebook e token de Página (F5-T07 passo 2).

Publicar numa Página exige o **token da Página**, não o do usuário. O token do usuário (longa
duração, trocado pelo fluxo da Meta do Instagram) lista as Páginas com `GET /me/accounts`; cada
item traz o `access_token` da Página. Esse token é o que vai para o cofre (credencial `meta`).
Escopos e a versão da Graph API seguem a documentação, a confirmar no spike (F5-T07 passo 1).
"""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.instagram.auth import GRAPH_VERSION

PAGE_SCOPES = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")


@dataclass(frozen=True)
class PageToken:
    page_id: str
    name: str
    access_token: str


def build_authorize_url(*, app_id: str, redirect_uri: str, state: str) -> str:
    query = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        "scope": ",".join(PAGE_SCOPES),
    }
    return f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth?{urlencode(query)}"


async def list_pages(
    user_token: str, transport: httpx.AsyncBaseTransport | None = None
) -> list[PageToken]:
    """Páginas que o usuário administra, com o token de cada uma."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.get(
                f"https://graph.facebook.com/{GRAPH_VERSION}/me/accounts",
                params={"access_token": user_token},
            )
        except httpx.TransportError as error:
            raise RetryableError("facebook.network", "sem conexão com a Meta") from error
    if response.status_code >= 500:
        raise RetryableError("facebook.unavailable", f"Meta indisponível ({response.status_code})")
    body: dict[str, Any] = response.json()
    if response.status_code >= 400 or "error" in body:
        raise PermanentError("facebook.pages_error", "não foi possível listar as Páginas")
    return [
        PageToken(
            page_id=str(item["id"]),
            name=str(item.get("name", "")),
            access_token=str(item["access_token"]),
        )
        for item in body.get("data", [])
    ]


def choose_page(pages: list[PageToken], page_id: str) -> PageToken:
    """A Página escolhida pelo usuário. Sem ela na lista, a conexão não é criada."""
    for page in pages:
        if page.page_id == page_id:
            return page
    raise PermanentError("facebook.page_not_found", "a Página não está na lista do usuário")
