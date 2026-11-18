import pytest
from pydantic import BaseModel

from autochannel.providers.llm.fake import FakeLLMProvider


class Idea(BaseModel):
    title: str


async def test_each_call_consumes_one_response() -> None:
    fake = FakeLLMProvider([{"title": "a"}, {"title": "b"}])
    first = await fake.generate_structured(system="s", user="u", schema=Idea)
    second = await fake.generate_structured(system="s", user="u", schema=Idea)
    assert first.parsed == Idea(title="a")
    assert second.parsed == Idea(title="b")
    assert len(fake.calls) == 2


async def test_queued_exception_is_raised() -> None:
    fake = FakeLLMProvider([RuntimeError("boom")])
    with pytest.raises(RuntimeError, match="boom"):
        await fake.generate_structured(system="s", user="u", schema=Idea)


async def test_empty_queue_fails_visibly() -> None:
    fake = FakeLLMProvider([])
    with pytest.raises(AssertionError, match="sem resposta"):
        await fake.generate_structured(system="s", user="u", schema=Idea)
