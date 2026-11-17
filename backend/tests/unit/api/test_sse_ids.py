import asyncio
from collections.abc import AsyncGenerator
from typing import Any

from autochannel.api.events import EventBus
from autochannel.api.v1.events import stream_events


class _Connected:
    async def is_disconnected(self) -> bool:
        return False


async def _next(stream: AsyncGenerator[str, None]) -> str:
    return await asyncio.wait_for(anext(stream), timeout=3)


def _publish_after_subscribing(bus: EventBus, **data: Any) -> None:
    bus.publish("job.updated", data)


async def test_new_connection_does_not_replay_old_history() -> None:
    bus = EventBus()
    for index in range(3):
        bus.publish("job.updated", {"old": index})
    stream = stream_events(_Connected(), bus, None, None)  # type: ignore[arg-type]
    pending = asyncio.ensure_future(_next(stream))
    await asyncio.sleep(0.05)

    _publish_after_subscribing(bus, fresh=True)
    chunk = await pending

    assert "id: 4" in chunk
    assert "fresh" in chunk
    assert "old" not in chunk
    await stream.aclose()


async def test_last_event_id_from_a_previous_process_does_not_swallow_new_events() -> None:
    """Depois de um reinício os ids voltam a 1; um Last-Event-ID 500 não pode calar o stream."""
    bus = EventBus()
    stream = stream_events(_Connected(), bus, None, 500)  # type: ignore[arg-type]
    pending = asyncio.ensure_future(_next(stream))
    await asyncio.sleep(0.05)

    _publish_after_subscribing(bus, after_restart=True)
    chunk = await pending

    assert "id: 1" in chunk
    assert "after_restart" in chunk
    await stream.aclose()


async def test_valid_last_event_id_still_replays_missed_events() -> None:
    bus = EventBus()
    for index in range(3):
        bus.publish("job.updated", {"i": index})
    stream = stream_events(_Connected(), bus, None, 1)  # type: ignore[arg-type]

    first = await _next(stream)
    second = await _next(stream)

    assert "id: 2" in first
    assert "id: 3" in second
    await stream.aclose()
