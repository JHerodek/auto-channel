import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.prompts.render import render


def test_template_cannot_reach_python_internals() -> None:
    with pytest.raises(DomainError) as error:
        render("{{ cycler.__init__.__globals__.os.getpid() }}", {})
    assert error.value.code == "prompt.invalid_template"


def test_broken_template_syntax_is_a_domain_error() -> None:
    with pytest.raises(DomainError) as error:
        render("{% if %}", {})
    assert error.value.code == "prompt.invalid_template"


def test_normal_variables_still_render() -> None:
    assert render("Olá {{ name }}", {"name": "Ana"}) == "Olá Ana"
