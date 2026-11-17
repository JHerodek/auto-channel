"""EventBus em memória: publica eventos, entrega a assinantes e guarda um buffer para Last-Event-ID.

Cada assinante tem uma fila limitada: se encher, descarta o evento mais antigo (o cliente lento
perde o passado, não trava quem publica). O buffer guarda os últimos eventos para reenvio.
"""

import asyncio
import uuid
from collections import deque
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from autochannel.db.base import utcnow

QUEUE_SIZE = 100
BUFFER_SIZE = 200


class Event(BaseModel):
    id: int
    type: str
    project_id: uuid.UUID | None
    data: dict[str, Any]
    at: datetime


class Subscription:
    def __init__(self, bus: "EventBus", project_id: uuid.UUID | None) -> None:
        self.queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.project_id = project_id
        self._bus = bus

    def accepts(self, event: Event) -> bool:
        """Sem projeto na assinatura: tudo. Com projeto: os do projeto e os sem projeto."""
        return self.project_id is None or event.project_id in (None, self.project_id)

    def close(self) -> None:
        self._bus._unsubscribe(self)


class EventBus:
    def __init__(self, buffer_size: int = BUFFER_SIZE) -> None:
        self._next_id = 1
        self._buffer: deque[Event] = deque(maxlen=buffer_size)
        self._subscribers: set[Subscription] = set()

    @property
    def last_id(self) -> int:
        """Id do último evento publicado neste processo (0 se nenhum)."""
        return self._next_id - 1

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(
        self, type_: str, data: dict[str, Any], project_id: uuid.UUID | None = None
    ) -> Event:
        """Não bloqueia: só enfileira (ou descarta o mais antigo) em cada assinante."""
        event = Event(
            id=self._next_id,
            type=type_,
            project_id=project_id,
            data=data,
            at=utcnow(),
        )
        self._next_id += 1
        self._buffer.append(event)
        for subscription in list(self._subscribers):
            if subscription.accepts(event):
                self._offer(subscription, event)
        return event

    @staticmethod
    def _offer(subscription: Subscription, event: Event) -> None:
        if subscription.queue.full():
            subscription.queue.get_nowait()  # descarta o mais antigo
        subscription.queue.put_nowait(event)

    def subscribe(self, project_id: uuid.UUID | None = None) -> Subscription:
        subscription = Subscription(self, project_id)
        self._subscribers.add(subscription)
        return subscription

    def _unsubscribe(self, subscription: Subscription) -> None:
        self._subscribers.discard(subscription)

    def replay_after(self, last_id: int, project_id: uuid.UUID | None = None) -> list[Event]:
        """Eventos do buffer com id maior que `last_id` (para o cabeçalho Last-Event-ID)."""
        probe = Subscription(self, project_id)
        return [e for e in self._buffer if e.id > last_id and probe.accepts(e)]
