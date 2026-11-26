"""Laço do agente: pede trabalho em volta, com espera crescente quando a rede falha (F6-T05).

Erro de autenticação (token revogado ou inválido) não se resolve sozinho: o laço para com erro
fatal, em vez de insistir para sempre com o mesmo token.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Final, Protocol

import httpx
import structlog

from autochannel.agent.client import AgentHttpError

MAX_BACKOFF_S: Final = 60.0
FATAL_STATUS: Final = frozenset({401, 403})
log = structlog.get_logger()


class AgentFatalError(Exception):
    """O agente não deve continuar com este token (revogado, inválido ou sem permissão)."""


class RunOnce(Protocol):
    async def run_once(self) -> bool: ...


def backoff_seconds(failures: int) -> float:
    """1 s, 2 s, 4 s... até 60 s."""
    return float(min(2 ** max(failures - 1, 0), MAX_BACKOFF_S))


async def run_loop(
    runner: RunOnce,
    *,
    stop: asyncio.Event,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
) -> None:
    """Chama `run_once` até `stop` ser marcado. Erro de rede espera e tenta de novo."""
    failures = 0
    while not stop.is_set():
        try:
            await runner.run_once()
            failures = 0
        except AgentHttpError as error:
            if error.status in FATAL_STATUS:
                raise AgentFatalError(f"token do agente recusado ({error.code})") from error
            failures += 1
            await _wait(failures, stop, sleep, f"HTTP {error.status}")
        except httpx.HTTPError as error:
            failures += 1
            await _wait(failures, stop, sleep, type(error).__name__)


async def _wait(
    failures: int,
    stop: asyncio.Event,
    sleep: Callable[[float], Awaitable[object]],
    reason: str,
) -> None:
    delay = backoff_seconds(failures)
    log.warning("agent_retry", reason=reason, delay_s=delay, failures=failures)
    if stop.is_set():
        return
    waiter = asyncio.ensure_future(sleep(delay))
    stopper = asyncio.ensure_future(stop.wait())
    _done, pending = await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
