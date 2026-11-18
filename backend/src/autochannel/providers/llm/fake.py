"""`FakeLLMProvider`: respostas enfileiradas, para testes e o perfil dev."""

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from autochannel.providers.llm.port import LLMResult


@dataclass
class FakeCall:
    system: str
    user: str
    schema: type[BaseModel]
    temperature: float


@dataclass
class FakeLLMProvider:
    responses: list[Any] = field(default_factory=list)
    name: str = "fake"
    model: str = "fake-model"
    calls: list[FakeCall] = field(default_factory=list)

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        self.calls.append(FakeCall(system, user, schema, temperature))
        if not self.responses:
            raise AssertionError("FakeLLMProvider sem resposta")
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        parsed = item if isinstance(item, schema) else schema.model_validate(item)
        return LLMResult(parsed=parsed, model=self.model, tokens_in=0, tokens_out=0)
