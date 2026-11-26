"""Laço do `autochannel agent run` (F6-T05): lease, execução e backoff em erro de rede."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol

import httpx

from autochannel.agent.runner import RunOutcome

BACKOFF_START_S = 2.0
BACKOFF_MAX_S = 120.0


class Runner(Protocol):
    def run_once(self) -> Awaitable[RunOutcome]: ...


async def run_agent_loop(
    runner: Runner,
    *,
    idle_sleep_s: float = 1.0,
    max_loops: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> int:
    """Roda até `max_loops` (ou para sempre). Devolve quantos jobs foram tratados."""
    handled = 0
    backoff = BACKOFF_START_S
    loops = 0
    while max_loops is None or loops < max_loops:
        loops += 1
        try:
            outcome = await runner.run_once()
        except httpx.TransportError:
            await sleep(backoff)
            backoff = min(backoff * 2, BACKOFF_MAX_S)
            continue
        backoff = BACKOFF_START_S
        if outcome.status == "idle":
            await sleep(idle_sleep_s)
        else:
            handled += 1
    return handled
