"""Conformidade (E): aviso de afiliado dos links ativos, licença NC e posição do aviso."""

import pytest

from autochannel.domain.compliance import disclosed_first, is_non_commercial
from autochannel.pipeline.seo import assemble_description, build_attribution_block

AVISO = "Contém links de afiliado: posso ganhar comissão."


def test_the_active_links_own_disclosure_is_what_counts() -> None:
    description = f"{AVISO}\n\nIntro do vídeo."

    assert disclosed_first(description, [AVISO])
    # o texto padrão não vale quando o link tem aviso próprio
    assert not disclosed_first("Este vídeo contém links de afiliado. Intro.", [AVISO])


def test_disclosure_comparison_ignores_case_and_repeated_spaces() -> None:
    description = "CONTÉM   LINKS DE AFILIADO:\nposso ganhar comissão.\n\nIntro."

    assert disclosed_first(description, [AVISO])


def test_every_distinct_disclosure_must_be_up_front() -> None:
    other = "Parceria paga com a marca X."
    description = f"{AVISO}\n\n{'texto ' * 100}\n\n{other}"

    assert not disclosed_first(description, [AVISO, other])
    assert disclosed_first(f"{AVISO}\n{other}\n\nIntro.", [AVISO, other])


def test_default_disclosure_still_works_without_links() -> None:
    assert disclosed_first("Este vídeo contém links de afiliado. Veja.")


@pytest.mark.parametrize(
    ("license_text", "flag", "expected"),
    [
        ("CC BY-NC 4.0", False, True),
        ("CC-BY-NC-SA", False, True),
        ("Non-Commercial use only", False, True),
        ("noncommercial", False, True),
        ("Non Commercial", False, True),
        ("Pixabay Content License", False, False),
        ("CC BY 4.0", False, False),
        ("Qualquer", True, True),
    ],
)
def test_non_commercial_detection(license_text: str, flag: bool, expected: bool) -> None:
    assert is_non_commercial(license_text, flag) is expected


def test_affiliate_disclosure_goes_before_the_intro_and_links_after_it() -> None:
    text = assemble_description(
        "Intro.",
        [],
        None,
        "Aviso geral.",
        ["#sono"],
        "",
        "Links de afiliado:\nLivro: https://exemplo.com/livro",
        AVISO,
    )

    assert text.index(AVISO) < text.index("Intro.") < text.index("Livro: https://")


def test_music_credit_is_added_to_the_attribution_block() -> None:
    block = build_attribution_block([("Ana", "pexels")], "Beto (CC BY 4.0)")

    assert block.splitlines() == ["Vídeos: Ana (Pexels)", "Música: Beto (CC BY 4.0)"]
    assert build_attribution_block([], "Beto") == "Música: Beto"
