"""Token de Página do Facebook (F5-T07 passo 2) com `MockTransport`."""

import httpx
import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.publishers.facebook.auth import PageToken, choose_page, list_pages


def _transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.facebook.com", request.url
        assert request.url.path.endswith("/me/accounts")
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "page-1", "name": "Canal", "access_token": "test-page-0001"},
                    {"id": "page-2", "name": "Outra", "access_token": "test-page-0002"},
                ]
            },
        )

    return httpx.MockTransport(handler)


async def test_the_chosen_page_comes_with_its_own_token() -> None:
    pages = await list_pages("test-user-0000", transport=_transport())

    chosen = choose_page(pages, "page-2")

    assert chosen == PageToken(page_id="page-2", name="Outra", access_token="test-page-0002")  # noqa: S106


async def test_a_page_not_in_the_list_is_refused() -> None:
    pages = await list_pages("test-user-0000", transport=_transport())

    with pytest.raises(PermanentError) as info:
        choose_page(pages, "page-9")

    assert info.value.code == "facebook.page_not_found"
