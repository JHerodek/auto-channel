from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from autochannel.api.errors import register_error_handlers
from autochannel.api.pagination import PageParams, decode_cursor, encode_cursor, get_page_params
from autochannel.domain.errors import DomainError


def test_cursor_round_trip_keeps_values() -> None:
    values: list[str | int | float] = ["2026-11-17T10:00:00Z", "a1b2", 42, 1.5]

    assert decode_cursor(encode_cursor(values)) == values


@pytest.mark.parametrize("bad_cursor", ["@@@", "bm90LWEtbGlzdA", "W3sib2JqIjoxfV0"])
def test_invalid_cursor_raises_domain_error(bad_cursor: str) -> None:
    with pytest.raises(DomainError) as info:
        decode_cursor(bad_cursor)

    assert info.value.code == "pagination.invalid_cursor"
    assert info.value.status == 400


def _build_app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/items")
    async def list_items(
        params: Annotated[PageParams, Depends(get_page_params)],
    ) -> dict[str, object]:
        return {"limit": params.limit, "cursor": params.cursor}

    return app


def test_default_limit_is_fifty() -> None:
    client = TestClient(_build_app())

    assert client.get("/items").json() == {"limit": 50, "cursor": None}


def test_limit_above_maximum_returns_422() -> None:
    client = TestClient(_build_app())

    response = client.get("/items", params={"limit": 201})

    assert response.status_code == 422
    assert response.json()["code"] == "validation.failed"
