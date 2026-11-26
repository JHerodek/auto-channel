"""Presença do agente: `online` enquanto foi visto há pouco; `revoked` vence tudo."""

from datetime import UTC, datetime
from typing import Final

ONLINE_WINDOW_S: Final = 45  # três batimentos perdidos (heartbeat a cada 15 s)
REVOKED: Final = "revoked"


def agent_status(status: str, last_seen_at: datetime | None, now: datetime) -> str:
    """Status exibido. `status` é o gravado: `revoked` ou qualquer outro (recalculado)."""
    if status == REVOKED:
        return REVOKED
    if last_seen_at is None:
        return "offline"
    seen = last_seen_at if last_seen_at.tzinfo is not None else last_seen_at.replace(tzinfo=UTC)
    age = (now - seen).total_seconds()
    return "online" if age <= ONLINE_WINDOW_S else "offline"
