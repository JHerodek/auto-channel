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
