import httpx

from autochannel.agent.loop import BACKOFF_START_S, run_agent_loop
from autochannel.agent.runner import RunOutcome


class ScriptedRunner:
    def __init__(self, script: list[object]) -> None:
        self.script = script
        self.calls = 0

    async def run_once(self) -> RunOutcome:
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step  # type: ignore[return-value]


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_idle_then_ok_counts_only_handled_jobs() -> None:
    runner = ScriptedRunner([RunOutcome("idle"), RunOutcome("ok"), RunOutcome("idle")])
    handled = await run_agent_loop(runner, max_loops=3, sleep=_no_sleep)
    assert handled == 1
    assert runner.calls == 3


async def test_network_error_backs_off_and_keeps_going() -> None:
    sleeps: list[float] = []

    async def record(seconds: float) -> None:
        sleeps.append(seconds)

    runner = ScriptedRunner([httpx.ConnectError("sem rede"), RunOutcome("ok")])
    handled = await run_agent_loop(runner, max_loops=2, sleep=record)
    assert handled == 1
    assert sleeps == [BACKOFF_START_S]
