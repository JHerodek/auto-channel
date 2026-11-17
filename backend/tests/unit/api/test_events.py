import uuid

from autochannel.api.events import QUEUE_SIZE, EventBus


async def test_three_events_arrive_in_order() -> None:
    bus = EventBus()
    subscription = bus.subscribe()

    for index in range(3):
        bus.publish("job.updated", {"i": index})

    received = [await subscription.queue.get() for _ in range(3)]
    assert [e.data["i"] for e in received] == [0, 1, 2]
    assert [e.id for e in received] == [1, 2, 3]


async def test_project_filter_passes_own_and_global_events_only() -> None:
    bus = EventBus()
    project_a = uuid.uuid4()
    project_b = uuid.uuid4()
    subscription = bus.subscribe(project_a)

    bus.publish("job.updated", {"who": "a"}, project_id=project_a)
    bus.publish("job.updated", {"who": "b"}, project_id=project_b)
    bus.publish("system.note", {"who": "global"})

    received = [await subscription.queue.get() for _ in range(2)]
    assert [e.data["who"] for e in received] == ["a", "global"]
    assert subscription.queue.empty()


async def test_full_queue_drops_the_oldest_event() -> None:
    bus = EventBus()
    subscription = bus.subscribe()

    for index in range(QUEUE_SIZE + 1):
        bus.publish("job.updated", {"i": index})

    first = await subscription.queue.get()
    assert first.data["i"] == 1  # o 0 foi descartado


async def test_unsubscribe_removes_the_subscriber() -> None:
    bus = EventBus()
    subscription = bus.subscribe()
    assert bus.subscriber_count == 1

    subscription.close()

    assert bus.subscriber_count == 0


async def test_replay_returns_events_after_last_id() -> None:
    bus = EventBus()
    for index in range(4):
        bus.publish("job.updated", {"i": index})

    replayed = bus.replay_after(2)

    assert [e.id for e in replayed] == [3, 4]
