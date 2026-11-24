"""Caminhos de retorno do OAuth isentos do token e da sessão (ADR-013, F5-T03)."""

import pytest

from autochannel.api.security import is_oauth_callback


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/oauth/youtube/callback",
        "/api/v1/oauth/tiktok/callback",
        "/api/v1/oauth/instagram/callback",
        "/api/v1/oauth/facebook/callback",
        "/api/v1/oauth/x/callback",
    ],
)
def test_known_return_paths_are_exempt(path: str) -> None:
    assert is_oauth_callback(path)


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/oauth/x/callback\n",  # `$` aceitaria a quebra de linha no fim
        "/api/v1/oauth/x/callback/",
        "/api/v1/oauth/evil/callback",
        "/api/v1/oauth/../oauth/x/callback",
        "/api/v1/oauth/X/callback",
        "/api/v1/projects/x/callback",
    ],
)
def test_other_paths_are_not_exempt(path: str) -> None:
    assert not is_oauth_callback(path)
