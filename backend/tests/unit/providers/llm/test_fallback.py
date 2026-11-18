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


async def test_reserves_are_tried_in_order_and_429_switches_even_when_short() -> None:
    primary = FakeLLMProvider([RateLimitedError(5.0)], name="gemini")
    ovh = FakeLLMProvider([ProviderUnavailableError("503")], name="ovh")
    kilo = FakeLLMProvider([OK], name="kilo")
    provider = FallbackLLMProvider(primary, [ovh, kilo], switch_on_rate_limit=True)

    result = await provider.generate_structured(system="s", user="u", schema=Idea)

    assert result.parsed == Idea(title="ok")
    assert len(ovh.calls) == 1
    assert provider.last_used == "kilo"


async def test_all_reserves_failing_raises_last_error() -> None:
    primary = FakeLLMProvider([ProviderUnavailableError("503")], name="gemini")
    ovh = FakeLLMProvider([RateLimitedError(30.0)], name="ovh")
    kilo = FakeLLMProvider([ProviderAuthError("401")], name="kilo")
    provider = FallbackLLMProvider(primary, [ovh, kilo])

    with pytest.raises(ProviderAuthError):
        await provider.generate_structured(system="s", user="u", schema=Idea)


async def test_short_429_still_propagates_without_the_switch_flag() -> None:
    primary = FakeLLMProvider([RateLimitedError(5.0)], name="gemini")
    reserve = FakeLLMProvider([OK], name="ovh")
    provider = FallbackLLMProvider(primary, [reserve])

    with pytest.raises(RateLimitedError):
        await provider.generate_structured(system="s", user="u", schema=Idea)
    assert reserve.calls == []
