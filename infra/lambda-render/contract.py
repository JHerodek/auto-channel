"""Contrato do evento de render do Lambda (F6-T03a). Só `dataclasses`: a imagem fica pequena.

Não importa nada do pacote `autochannel`; o formato é o mesmo do lease do agente (F6-T01a).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ContractError(ValueError):
    """Evento fora do contrato."""


@dataclass(frozen=True)
class Input:
    name: str
    url: str


@dataclass(frozen=True)
class Output:
    url: str
    key: str


@dataclass(frozen=True)
class Expect:
    frame_count: int | None
    segment_hash: str | None


@dataclass(frozen=True)
class Callback:
    url: str
    secret_param: str


@dataclass(frozen=True)
class Event:
    job_id: str
    args: list[str]
    inputs: list[Input]
    output: Output
    expect: Expect | None
    callback: Callback | None


def _require(raw: dict[str, Any], key: str) -> Any:
    if key not in raw or raw[key] in (None, "", []):
        raise ContractError(f"campo obrigatório ausente: {key}")
    return raw[key]


def parse_event(raw: dict[str, Any]) -> Event:
    job_id = str(_require(raw, "job_id"))
    args = _require(raw, "args")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ContractError("args precisa ser uma lista de textos")
    inputs = [
        Input(name=str(i["name"]), url=str(i["url"])) for i in _require(raw, "inputs")
    ]
    out = _require(raw, "output")
    output = Output(url=str(_require(out, "url")), key=str(_require(out, "key")))
    expect_raw = raw.get("expect")
    expect = None
    if expect_raw:
        frame_count = expect_raw.get("frame_count")
        expect = Expect(
            frame_count=int(frame_count) if frame_count is not None else None,
            segment_hash=expect_raw.get("segment_hash"),
        )
    callback_raw = raw.get("callback")
    callback = None
    if callback_raw:
        callback = Callback(
            url=str(_require(callback_raw, "url")),
            secret_param=str(_require(callback_raw, "secret_param")),
        )
    return Event(
        job_id=job_id,
        args=list(args),
        inputs=inputs,
        output=output,
        expect=expect,
        callback=callback,
    )
