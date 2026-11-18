import pytest
from pydantic import BaseModel

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.fallback import FallbackLLMProvider


class Idea(BaseModel):
    title: str


OK = {"title": "ok"}


@pytest.mark.parametrize(
    ("primary_reply", "expect_secondary", "expected_error"),
    [
        (OK, False, None),  # primário ok → primário
        (ProviderUnavailableError("503"), True, None),  # indisponível → secundário
        (RateLimitedError(5.0), False, RateLimitedError),  # espera curta → propaga
        (RateLimitedError(300.0), True, None),  # espera longa → secundário
        (ProviderAuthError("401"), False, ProviderAuthError),  # chave → propaga
    ],
)
async def test_fallback_decision_table(
    primary_reply: object, expect_secondary: bool, expected_error: type[Exception] | None
) -> None:
    primary = FakeLLMProvider([primary_reply], name="primary")
    secondary = FakeLLMProvider([OK], name="secondary")
    provider = FallbackLLMProvider(primary, secondary)

    if expected_error is not None:
        with pytest.raises(expected_error):
            await provider.generate_structured(system="s", user="u", schema=Idea)
        assert len(secondary.calls) == (1 if expect_secondary else 0)
        return

    result = await provider.generate_structured(system="s", user="u", schema=Idea)
    assert result.parsed == Idea(title="ok")
    assert len(secondary.calls) == (1 if expect_secondary else 0)
    assert provider.last_used == ("secondary" if expect_secondary else "primary")
