from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from google.genai import errors as genai_errors
from pydantic import BaseModel

from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.gemini import GeminiProvider


class Ideas(BaseModel):
    title: str


def _response(text: str, prompt: int = 10, out: int = 5) -> Any:
    usage = SimpleNamespace(prompt_token_count=prompt, candidates_token_count=out)
    return SimpleNamespace(text=text, usage_metadata=usage)


class FakeModels:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, outcomes: list[Any]) -> None:
        self.models = FakeModels(outcomes)
        self.aio = SimpleNamespace(models=self.models)


def _provider(outcomes: list[Any]) -> tuple[GeminiProvider, FakeClient]:
    client = FakeClient(outcomes)
    provider = GeminiProvider("test-key-0000", "gemini-test", client_factory=lambda _k: client)
    return provider, client


async def _call(provider: GeminiProvider) -> Any:
    return await provider.generate_structured(system="sys", user="usr", schema=Ideas)


async def test_valid_json_is_parsed_with_usage() -> None:
    provider, client = _provider([_response('{"title": "5 hábitos"}')])
    result = await _call(provider)
    assert result.parsed == Ideas(title="5 hábitos")
    assert (result.tokens_in, result.tokens_out, result.model) == (10, 5, "gemini-test")
    config = client.models.calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.system_instruction == "sys"


async def test_invalid_then_valid_retries_once() -> None:
    provider, client = _provider([_response("não é json"), _response('{"title": "ok"}')])
    result = await _call(provider)
    assert result.parsed == Ideas(title="ok")
    assert len(client.models.calls) == 2
    assert "Sua resposta anterior era inválida" in client.models.calls[1]["contents"]


async def test_two_invalid_outputs_raise() -> None:
    provider, _ = _provider([_response("x"), _response("y")])
    with pytest.raises(InvalidModelOutputError):
        await _call(provider)


async def test_429_becomes_rate_limited_with_retry_delay() -> None:
    error = genai_errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "details": [{"retryDelay": "12s"}],
            }
        },
    )
    provider, _ = _provider([error])
    with pytest.raises(RateLimitedError) as info:
        await _call(provider)
    assert info.value.retry_after_s == 12.0


async def test_401_is_auth_error_and_5xx_is_unavailable() -> None:
    auth = genai_errors.APIError(401, {"error": {"message": "bad key"}})
    provider, _ = _provider([auth])
    with pytest.raises(ProviderAuthError):
        await _call(provider)

    server = genai_errors.APIError(503, {"error": {"message": "busy"}})
    provider, _ = _provider([server])
    with pytest.raises(ProviderUnavailableError):
        await _call(provider)


@pytest.mark.parametrize("error", [httpx.ReadTimeout("lento"), TimeoutError()])
async def test_timeout_and_network_errors_become_provider_unavailable(error: Exception) -> None:
    provider, _ = _provider([error])
    with pytest.raises(ProviderUnavailableError):
        await _call(provider)
