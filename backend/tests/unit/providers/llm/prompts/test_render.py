import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.prompts.render import render


def test_renders_variables() -> None:
    assert render("Nicho: {{ niche }}", {"niche": "saúde"}) == "Nicho: saúde"


def test_missing_variable_is_an_explicit_error() -> None:
    with pytest.raises(DomainError) as info:
        render("Nicho: {{ niche }}", {})
    assert info.value.code == "prompt.missing_variable"
    assert info.value.status == 422
