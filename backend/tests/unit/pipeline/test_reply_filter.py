"""Filtro de links e contatos no rascunho de resposta (F3-T07b)."""

import pytest

from autochannel.pipeline.engagement import _reply_problems


@pytest.mark.parametrize(
    "text",
    [
        "Veja em https://exemplo.com/oferta",
        "Acesse www.exemplo.com",
        "Clique em bit.ly/3abcde e confira",
        "Entre em meusite.com.br para saber mais",
        "fala com a gente no site exemplo . com",
        "visite exemplo[.]com agora",
        "visite exemplo dot com agora",
        "me chama no 11 98765-4321",
        "whatsapp +55 (11) 98765 4321",
        "tinyurl.com/xyz",
        "t.me/canalgolpe",
        "exem​plo.com",
    ],
)
def test_links_domains_and_phones_are_refused(text: str) -> None:
    assert _reply_problems(text)


@pytest.mark.parametrize(
    "text",
    [
        "Obrigada pelo carinho! Que bom que ajudou.",
        "Foram 3 passos em 10 minutos.",
        "Dormir cedo ajuda. Obrigado por assistir!",
        "Em 2026 vamos fazer mais vídeos assim.",
    ],
)
def test_plain_replies_pass(text: str) -> None:
    assert _reply_problems(text) == []
