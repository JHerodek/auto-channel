from fastapi.testclient import TestClient

from autochannel import __version__
from autochannel.api.main import create_app


def test_healthz_responde_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
