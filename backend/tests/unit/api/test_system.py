from fastapi.testclient import TestClient

from autochannel import __version__


def test_version_endpoint_returns_package_version(local_client: TestClient) -> None:
    response = local_client.get("/api/v1/system/version")

    assert response.status_code == 200
    assert response.json() == {"version": __version__}
