# ruff: noqa: S105  (valor inventado "test-…"; o nome da variável contém "token")
"""Despacho de token por plataforma no pipeline de publicação (F5-T14)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.pipeline import publish


def _account(platform: str, status: str = "connected") -> Any:
    return SimpleNamespace(
        platform=platform, status=status, connected_at=datetime(2026, 11, 25, tzinfo=UTC)
    )


def test_every_network_with_a_publisher_has_a_token_provider() -> None:
    assert set(publish._token_providers()) == {"youtube", "tiktok", "instagram", "facebook"}


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
async def test_meta_networks_no_longer_fail_with_no_token_provider(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_provider(session: object, kek: object, account: object, **kwargs: object) -> str:
        return "test-token-0000"

    providers = {**publish._token_providers(), platform: fake_provider}
    monkeypatch.setattr(publish, "_token_providers", lambda: providers)
    ctx = cast(Any, SimpleNamespace(kek=object(), session_factory=object()))

    token = await publish._access_token(cast(Any, None), ctx, _account(platform))

    assert token == "test-token-0000"


async def test_a_network_without_provider_still_fails_clearly() -> None:
    ctx = cast(Any, SimpleNamespace(kek=object(), session_factory=object()))
    with pytest.raises(PermanentError) as info:
        await publish._access_token(cast(Any, None), ctx, _account("x"))
    assert info.value.code == "publish.no_token_provider"
