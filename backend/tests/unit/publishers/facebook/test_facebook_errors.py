"""Mensagens pt-BR dos erros da Meta para a Página do Facebook (F5-T07 passo 4)."""

from typing import Any

import pytest

from autochannel.publishers.facebook.errors import status_error_message, user_message


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"error": {"code": 190}}, "reconecte a Página"),
        ({"error": {"code": 200}}, "permissão da Meta"),
        ({"error": {"code": 613}}, "será tentada de novo"),
        ({"error": {"code": 1}}, "recusou a publicação na Página"),
    ],
)
def test_meta_errors_become_actionable_messages(body: dict[str, Any], expected: str) -> None:
    assert expected in user_message(body)


def test_status_error_mentions_the_failure() -> None:
    assert status_error_message({"status": {"video_status": "error"}}).endswith("error")
    assert status_error_message({}) == "o processamento do vídeo falhou"
