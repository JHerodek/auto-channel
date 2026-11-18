import uuid
from datetime import UTC, datetime, timedelta

import pytest

from autochannel.jobs.ratelimit import LIMITS, BucketState, Limits, try_acquire
from autochannel.providers.registry import ProviderRegistry
from autochannel.settings.resolver import ResolvedSettings

NOW = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)


class _Settings:
    def __init__(self, values: dict[str, object]) -> None:
        self._values = values

    async def resolve_for(
        self, namespace: str, project_id: uuid.UUID | None = None, **_: object
    ) -> ResolvedSettings:
        return ResolvedSettings(values=self._values)


class _Credentials:
    async def list_for(self, scope: object) -> list[object]:
        return []


async def test_settings_limits_are_loaded_into_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(LIMITS, "gemini", raising=False)  # restaura o estado ao sair do teste
    values = {"provider": "fake", "model": "m", "temperature": 0.7, "rpm": 5, "rpd": 2}
    registry = ProviderRegistry(_Credentials(), _Settings(values), allow_fake=True)  # type: ignore[arg-type]
    await registry.llm(uuid.uuid4())
    assert LIMITS["fake"].rpd == 2
    assert LIMITS["fake"].rpm == 5
    monkeypatch.delitem(LIMITS, "fake", raising=False)


def test_rpd_blocks_after_daily_quota() -> None:
    limits = Limits(rpd=2)
    state = BucketState(
        tokens=0, refilled_at=NOW, day_used=0, day_resets_at=NOW + timedelta(hours=9)
    )
    assert try_acquire(state, limits, NOW).allowed
    assert try_acquire(state, limits, NOW).allowed
    third = try_acquire(state, limits, NOW)
    assert not third.allowed
    assert third.reason == "rpd"
