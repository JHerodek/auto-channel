from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from autochannel.api.errors import register_error_handlers
from autochannel.domain.errors import DomainError


class _Body(BaseModel):
    name: str


def _build_app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/domain-error")
    async def raise_domain_error() -> None:
        raise DomainError(code="x.test", title="Título", status=409)

    @app.post("/needs-body")
    async def needs_body(body: _Body) -> dict[str, str]:
        return {"name": body.name}

    return app


def test_domain_error_becomes_problem_details() -> None:
    client = TestClient(_build_app())

    response = client.get("/domain-error")

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "x.test"
    assert body["title"] == "Título"
    assert body["type"] == "about:blank"
    assert body["instance"] == "/domain-error"
    assert body["errors"] == []


def test_invalid_body_returns_422_with_field_errors() -> None:
    client = TestClient(_build_app())

    response = client.post("/needs-body", json={})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "validation.failed"
    assert body["errors"][0]["field"] == "body.name"


def test_unknown_route_returns_404_problem_details() -> None:
    client = TestClient(_build_app())

    response = client.get("/nao-existe")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "http.404"
