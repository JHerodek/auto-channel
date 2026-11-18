import httpx
import pytest

from autochannel.publishers.youtube.tokens import RevokedGrantError, refresh_access_token


async def test_refresh_returns_a_new_access_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert b"grant_type=refresh_token" in request.content
        return httpx.Response(200, json={"access_token": "novo", "expires_in": 3600})

    new_access = await refresh_access_token(
        client_id="cid",
        client_secret=None,
        refresh_token="rt",  # noqa: S106 (valor de teste)
        transport=httpx.MockTransport(handler),
    )
    assert new_access == "novo"


async def test_invalid_grant_means_revoked() -> None:
    transport = httpx.MockTransport(lambda _r: httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(RevokedGrantError):
        await refresh_access_token(
            client_id="cid",
            client_secret=None,
            refresh_token="rt",  # noqa: S106 (valor de teste)
            transport=transport,
        )
