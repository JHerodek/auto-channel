from fastapi.testclient import TestClient

from autochannel import __version__
from autochannel.api.main import create_app


def test_version_endpoint_returns_package_version() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/system/version")

    assert response.status_code == 200
    assert response.json() == {"version": __version__}
