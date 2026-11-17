from fastapi.testclient import TestClient

from autochannel import __version__
from autochannel.api.main import create_app
from tests.conftest import LOCAL_BASE_URL


def test_healthz_returns_ok(local_client: TestClient) -> None:
    response = local_client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_healthz_is_open_without_token() -> None:
    client = TestClient(create_app(), base_url=LOCAL_BASE_URL)

    response = client.get("/healthz")

    assert response.status_code == 200
