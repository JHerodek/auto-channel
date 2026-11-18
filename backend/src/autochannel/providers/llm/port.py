"""Porta `LLMProvider`: todo provedor de texto implementa este Protocol."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    parsed: T
    model: str
    tokens_in: int
    tokens_out: int


class LLMProvider(Protocol):
    name: str

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]: ...
