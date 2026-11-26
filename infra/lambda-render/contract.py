"""Contrato do evento do Lambda de render (F6-T03a). Só `dataclasses`: a imagem fica pequena.

Mesmo formato do lease do agente (F6-T01b), mais o bloco `callback` (usado no T03b).
"""

from dataclasses import dataclass, field
from typing import Any

MAX_INPUTS = 4


@dataclass(frozen=True)
class InputSpec:
    name: str
    url: str


@dataclass(frozen=True)
class OutputSpec:
    url: str
    key: str


@dataclass(frozen=True)
class Expect:
    frame_count: int
    segment_hash: str


@dataclass(frozen=True)
class Callback:
    url: str
    secret_param: str


@dataclass(frozen=True)
class Event:
    job_id: str
    args: list[str]
    inputs: list[InputSpec]
    output: OutputSpec
    expect: Expect
    callback: Callback | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class EventError(ValueError):
    """Evento fora do contrato: nada é executado."""


def _require(data: dict[str, Any], key: str) -> Any:
    if key not in data:
        raise EventError(f"campo ausente: {key}")
    return data[key]


def parse_event(data: dict[str, Any]) -> Event:
    if not isinstance(data, dict):
        raise EventError("evento precisa ser um objeto")
    inputs_raw = _require(data, "inputs")
    if not isinstance(inputs_raw, list) or len(inputs_raw) > MAX_INPUTS:
        raise EventError("inputs inválidos")
    inputs = [InputSpec(name=str(i["name"]), url=str(i["url"])) for i in inputs_raw]
    output_raw = _require(data, "output")
    expect_raw = _require(data, "expect")
    callback_raw = data.get("callback")
    callback = (
        Callback(url=str(callback_raw["url"]), secret_param=str(callback_raw["secret_param"]))
        if callback_raw
        else None
    )
    return Event(
        job_id=str(_require(data, "job_id")),
        args=[str(a) for a in _require(data, "args")],
        inputs=inputs,
        output=OutputSpec(url=str(output_raw["url"]), key=str(output_raw["key"])),
        expect=Expect(
            frame_count=int(expect_raw["frame_count"]), segment_hash=str(expect_raw["segment_hash"])
        ),
        callback=callback,
    )
