import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    ProviderAuthError,
    RateLimitedError,
)
from autochannel.providers.llm.openai_compat import OpenAICompatProvider


class Ideas(BaseModel):
    title: str


def _chat(content: str) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }


Handler = Callable[[httpx.Request], httpx.Response]


def _provider(handler: Handler, calls: list[httpx.Request] | None = None) -> OpenAICompatProvider:
    def wrapped(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return handler(request)

    return OpenAICompatProvider(
        "https://api.example.test/v1",
        "test-key-0000",
        "modelo-x",
        transport=httpx.MockTransport(wrapped),
    )


async def test_success_parses_and_sends_json_schema() -> None:
    calls: list[httpx.Request] = []
    provider = _provider(lambda _r: httpx.Response(200, json=_chat('{"title": "ok"}')), calls)
    result = await provider.generate_structured(system="s", user="u", schema=Ideas)
    assert result.parsed == Ideas(title="ok")
    assert (result.tokens_in, result.tokens_out, result.model) == (7, 3, "modelo-x")
    sent = json.loads(calls[0].content)
    assert sent["response_format"]["type"] == "json_schema"
    assert calls[0].headers["Authorization"] == "Bearer test-key-0000"
    assert str(calls[0].url) == "https://api.example.test/v1/chat/completions"


async def test_invalid_then_valid_retries_once() -> None:
    replies = iter([_chat("não é json"), _chat('{"title": "ok"}')])
    calls: list[httpx.Request] = []
    provider = _provider(lambda _r: httpx.Response(200, json=next(replies)), calls)
    result = await provider.generate_structured(system="s", user="u", schema=Ideas)
    assert result.parsed == Ideas(title="ok")
    assert len(calls) == 2


async def test_two_invalid_outputs_raise() -> None:
    provider = _provider(lambda _r: httpx.Response(200, json=_chat("x")))
    with pytest.raises(InvalidModelOutputError):
        await provider.generate_structured(system="s", user="u", schema=Ideas)


async def test_429_with_retry_after_becomes_rate_limited() -> None:
    provider = _provider(lambda _r: httpx.Response(429, headers={"Retry-After": "7"}))
    with pytest.raises(RateLimitedError) as info:
        await provider.generate_structured(system="s", user="u", schema=Ideas)
    assert info.value.retry_after_s == 7.0


async def test_401_becomes_auth_error() -> None:
    provider = _provider(lambda _r: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(ProviderAuthError):
        await provider.generate_structured(system="s", user="u", schema=Ideas)


class Nested(BaseModel):
    title: str
    tags: list[str] = []


class Wrapper(BaseModel):
    main: Nested
    extra: Nested | None = None


def _formats(calls: list[httpx.Request]) -> list[dict[str, Any]]:
    return [json.loads(call.content)["response_format"] for call in calls]


def test_strict_schema_requires_every_field_and_forbids_extras() -> None:
    from autochannel.providers.llm.openai_compat import strict_json_schema

    original = Wrapper.model_json_schema()
    strict = strict_json_schema(original)

    assert strict["additionalProperties"] is False
    assert strict["required"] == ["main", "extra"]
    nested = strict["$defs"]["Nested"]
    assert nested["additionalProperties"] is False
    assert nested["required"] == ["title", "tags"]
    assert "additionalProperties" not in original  # the input is not mutated


async def test_first_call_sends_the_strict_schema() -> None:
    calls: list[httpx.Request] = []
    provider = _provider(lambda _r: httpx.Response(200, json=_chat('{"title": "ok"}')), calls)

    await provider.generate_structured(system="s", user="u", schema=Ideas)

    sent = _formats(calls)[0]
    assert sent["json_schema"]["strict"] is True
    assert sent["json_schema"]["schema"]["additionalProperties"] is False


async def test_a_400_steps_down_to_schema_without_strict() -> None:
    calls: list[httpx.Request] = []
    replies = iter([httpx.Response(400), httpx.Response(200, json=_chat('{"title": "ok"}'))])
    provider = _provider(lambda _r: next(replies), calls)

    result = await provider.generate_structured(system="s", user="u", schema=Ideas)

    assert result.parsed == Ideas(title="ok")
    formats = _formats(calls)
    assert [f["type"] for f in formats] == ["json_schema", "json_schema"]
    assert "strict" in formats[0]["json_schema"]
    assert "strict" not in formats[1]["json_schema"]


async def test_two_400s_fall_back_to_json_object_with_the_schema_in_the_prompt() -> None:
    calls: list[httpx.Request] = []
    replies = iter(
        [
            httpx.Response(422),
            httpx.Response(400),
            httpx.Response(200, json=_chat('{"title": "ok"}')),
        ]
    )
    provider = _provider(lambda _r: next(replies), calls)

    result = await provider.generate_structured(system="s", user="u", schema=Ideas)

    assert result.parsed == Ideas(title="ok")
    assert [f["type"] for f in _formats(calls)] == ["json_schema", "json_schema", "json_object"]
    system_prompt = json.loads(calls[-1].content)["messages"][0]["content"]
    assert "JSON Schema" in system_prompt
    assert '"title"' in system_prompt


async def test_the_working_format_is_remembered_between_calls() -> None:
    calls: list[httpx.Request] = []
    replies = iter(
        [
            httpx.Response(400),
            httpx.Response(200, json=_chat('{"title": "a"}')),
            httpx.Response(200, json=_chat('{"title": "b"}')),
        ]
    )
    provider = _provider(lambda _r: next(replies), calls)

    await provider.generate_structured(system="s", user="u", schema=Ideas)
    await provider.generate_structured(system="s", user="u", schema=Ideas)

    assert len(calls) == 3  # the second call goes straight to the accepted format
    assert "strict" not in _formats(calls)[2]["json_schema"]


async def test_400_on_the_last_format_is_a_plain_error() -> None:
    from autochannel.providers.llm.errors import LLMError

    provider = _provider(lambda _r: httpx.Response(400))

    with pytest.raises(LLMError, match="HTTP 400"):
        await provider.generate_structured(system="s", user="u", schema=Ideas)


async def test_invalid_json_in_json_object_mode_still_retries_once_then_fails() -> None:
    replies = iter(
        [httpx.Response(400), httpx.Response(400)] + [httpx.Response(200, json=_chat("lixo"))] * 2
    )
    provider = _provider(lambda _r: next(replies))

    with pytest.raises(InvalidModelOutputError):
        await provider.generate_structured(system="s", user="u", schema=Ideas)
