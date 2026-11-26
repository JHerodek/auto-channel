"""`publication.updated` no envio (F5-T11): a tela Publicações atualiza por SSE, sem polling."""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_publish import _ctx, _seed
from tests.integration.pipeline.test_publish_multi import _add_instagram, _PerPlatform
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.jobs.errors import PermanentError
from autochannel.pipeline import publish


class _RecordingBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any], Any]] = []

    def publish(self, name: str, data: dict[str, Any], *, project_id: Any = None) -> None:
        self.events.append((name, data, project_id))

    def statuses(self) -> list[str]:
        return [data["status"] for name, data, _ in self.events if name == "publication.updated"]


@pytest.fixture
def token_for_any_account(monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(*_args: object) -> str:
        return "test-key-0000"

    monkeypatch.setattr(publish, "_access_token", token)


async def test_success_announces_uploading_then_uploaded(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _production_id, youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    picker = _PerPlatform(failing="none")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(publish, "publisher_for_account", lambda account: picker(account.platform))
    bus = _RecordingBus()
    ctx = _ctx(factory, project_id, tmp_path)
    ctx.event_bus = bus  # type: ignore[assignment]

    await publish.upload_publication(ctx, {"publication_id": str(youtube_pub)})

    assert bus.statuses() == ["uploading", "uploaded"]
    assert all(project == project_id for _, _, project in bus.events)


async def test_failure_announces_failed(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    instagram_pub = await _add_instagram(factory, project_id, production_id)
    picker = _PerPlatform(failing="instagram")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(publish, "publisher_for_account", lambda account: picker(account.platform))
    bus = _RecordingBus()
    ctx = _ctx(factory, project_id, tmp_path)
    ctx.event_bus = bus  # type: ignore[assignment]

    with pytest.raises(PermanentError):
        await publish.upload_publication(ctx, {"publication_id": str(instagram_pub)})

    assert bus.statuses()[-1] == "failed"


async def test_no_bus_means_no_announcement_and_no_error(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    token_for_any_account: None,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _production_id, youtube_pub = await _seed(
        factory, tmp_path, status="PUBLISHING", audited=True
    )
    picker = _PerPlatform(failing="none")
    monkeypatch.setattr(publish, "publisher_for", picker)
    monkeypatch.setattr(publish, "publisher_for_account", lambda account: picker(account.platform))
    ctx = _ctx(factory, project_id, tmp_path)
    assert ctx.event_bus is None

    result = await publish.upload_publication(ctx, {"publication_id": str(youtube_pub)})
    assert result["cached"] is False
