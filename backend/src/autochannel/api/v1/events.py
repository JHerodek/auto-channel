"""SSE: `GET /api/v1/events?project_id=…`. A segurança (Origin e token) vem do middleware."""

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from autochannel.api.events import Event, EventBus

router = APIRouter(tags=["eventos"])

PING_SECONDS = 15
TICK_SECONDS = 1.0


def format_event(event: Event) -> str:
    payload = json.dumps(event.data, default=str, ensure_ascii=False)
    return f"id: {event.id}\nevent: {event.type}\ndata: {payload}\n\n"


async def stream_events(
    request: Request,
    bus: EventBus,
    project_id: uuid.UUID | None,
    last_event_id: int | None,
) -> AsyncGenerator[str, None]:
    """`last_event_id` nulo (conexão nova) começa do evento atual, sem reenviar o histórico.

    Os ids recomeçam em 1 a cada processo: um `Last-Event-ID` maior que o id atual vem de um
    processo anterior e não vale, senão todo evento novo seria descartado como "já enviado".
    """
    subscription = bus.subscribe(project_id)
    try:
        current = bus.last_id
        if last_event_id is None or last_event_id > current:
            last_sent = current
        else:
            last_sent = last_event_id
            for event in bus.replay_after(last_event_id, project_id):
                yield format_event(event)
                last_sent = event.id
        idle = 0.0
        while True:
            if await request.is_disconnected():
                return
            try:
                event = await asyncio.wait_for(subscription.queue.get(), timeout=TICK_SECONDS)
            except TimeoutError:
                idle += TICK_SECONDS
                if idle >= PING_SECONDS:
                    idle = 0.0
                    yield ": ping\n\n"
                continue
            idle = 0.0
            if event.id <= last_sent:
                continue
            last_sent = event.id
            yield format_event(event)
    finally:
        subscription.close()


@router.get("/events")
async def events(
    request: Request,
    project_id: uuid.UUID | None = None,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    bus: EventBus = request.app.state.event_bus
    last = int(last_event_id) if last_event_id and last_event_id.isdigit() else None
    return StreamingResponse(
        stream_events(request, bus, project_id, last),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
