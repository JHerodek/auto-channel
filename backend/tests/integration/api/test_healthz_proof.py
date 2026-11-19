"""/healthz prova que quem responde conhece o token (F2-T04, achado M1 da auditoria).

Sem isso, um processo local que ocupe a porta antes do backend responderia 200 ao /healthz, e o
Electron entregaria o cookie com o token a ele. O desafio é um HMAC-SHA256 do `challenge` com o
token.
"""

import hashlib
import hmac

from fastapi.testclient import TestClient

from autochannel.api.security import SecuritySettings


def _expected(token: str, challenge: str) -> str:
    return hmac.new(token.encode(), challenge.encode(), hashlib.sha256).hexdigest()


def test_healthz_answers_the_challenge_with_a_proof(
    api_client: TestClient, local_security: SecuritySettings
) -> None:
    response = api_client.get("/healthz", params={"challenge": "abc123"})

    assert response.status_code == 200
    assert response.json()["proof"] == _expected(local_security.token, "abc123")


def test_the_proof_depends_on_the_challenge(
    api_client: TestClient, local_security: SecuritySettings
) -> None:
    first = api_client.get("/healthz", params={"challenge": "um"}).json()["proof"]
    second = api_client.get("/healthz", params={"challenge": "dois"}).json()["proof"]

    assert first != second


def test_the_proof_never_contains_the_token(
    api_client: TestClient, local_security: SecuritySettings
) -> None:
    response = api_client.get("/healthz", params={"challenge": "x"})

    assert local_security.token not in response.text


def test_without_a_challenge_there_is_no_proof(api_client: TestClient) -> None:
    body = api_client.get("/healthz").json()

    assert body["status"] == "ok"
    assert "proof" not in body


def test_an_oversized_challenge_is_rejected(api_client: TestClient) -> None:
    response = api_client.get("/healthz", params={"challenge": "x" * 200})

    assert response.status_code == 422


def test_healthz_still_needs_no_token(
    api_client: TestClient, local_security: SecuritySettings
) -> None:
    api_client.cookies.clear()

    response = api_client.get("/healthz", params={"challenge": "abc"})

    assert response.status_code == 200
