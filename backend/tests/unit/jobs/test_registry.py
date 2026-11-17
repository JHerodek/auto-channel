from typing import Any

import pytest

from autochannel.jobs import registry
from autochannel.jobs.registry import JobContext, job_handler


async def _noop(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any] | None:
    return None


def test_registering_two_handlers_for_the_same_type_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry, "HANDLERS", {})

    job_handler("unit.dup")(_noop)
    with pytest.raises(ValueError, match=r"unit\.dup"):
        job_handler("unit.dup")(_noop)
