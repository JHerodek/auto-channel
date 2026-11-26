"""Laço do agente (F6-T05, passo 5): parada, espera crescente e erro fatal. Sem rede."""

import asyncio
from typing import Any

import httpx
import pytest

from autochannel.agent.client import AgentHttpError
from autochannel.agent.service import MAX_BACKOFF_S, AgentFatalError, backoff_seconds, run_loop


class FakeRunner:
    """Cada chamada consome um comportamento: `None` = trabalho feito, ou uma exceção."""

    def __init__(
        self, script: list[Any], stop: asyncio.Event, stop_after: int | None = None
    ) -> None:
        self.script = list(script)
        self.stop = stop
        self.stop_after = stop_after
        self.calls = 0

    async def run_once(self) -> bool:
        self.calls += 1
        if self.stop_after is not None and self.calls >= self.stop_after:
            self.stop.set()
        if not self.script:
            self.stop.set()
            return False
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return True


async def _no_sleep(_: float) -> None:
    return None


def test_backoff_doubles_and_is_capped() -> None:
    assert [backoff_seconds(n) for n in (1, 2, 3, 4)] == [1.0, 2.0, 4.0, 8.0]
    assert backoff_seconds(50) == MAX_BACKOFF_S


def test_loop_stops_after_two_turns_when_asked() -> None:
    stop = asyncio.Event()
    runner = FakeRunner([None, None, None], stop, stop_after=2)
    asyncio.run(run_loop(runner, stop=stop, sleep=_no_sleep))
    assert runner.calls == 2


def test_network_error_waits_then_tries_again() -> None:
    stop = asyncio.Event()
    waits: list[float] = []

    async def record(delay: float) -> None:
        waits.append(delay)

    runner = FakeRunner([httpx.ConnectError("sem rede"), httpx.ConnectError("ainda"), None], stop)
    asyncio.run(run_loop(runner, stop=stop, sleep=record))
    assert waits == [1.0, 2.0]
    assert runner.calls == 4  # duas falhas, um trabalho e a volta em que o script acaba


def test_revoked_or_refused_token_stops_the_agent() -> None:
    stop = asyncio.Event()
    runner = FakeRunner([AgentHttpError(401, "agent.revoked")], stop)
    with pytest.raises(AgentFatalError, match=r"agent\.revoked"):
        asyncio.run(run_loop(runner, stop=stop, sleep=_no_sleep))


def test_server_error_is_retried_not_fatal() -> None:
    stop = asyncio.Event()
    runner = FakeRunner([AgentHttpError(503, "http_error"), None], stop, stop_after=2)
    asyncio.run(run_loop(runner, stop=stop, sleep=_no_sleep))
    assert runner.calls == 2


def test_stop_set_during_a_wait_ends_without_another_call() -> None:
    stop = asyncio.Event()

    async def set_stop_while_waiting(_: float) -> None:
        stop.set()
        await asyncio.sleep(3600)  # só cancelado: o laço não pode ficar preso aqui

    runner = FakeRunner([httpx.ReadTimeout("lento")], stop)
    asyncio.run(run_loop(runner, stop=stop, sleep=set_stop_while_waiting))
    assert runner.calls == 1
