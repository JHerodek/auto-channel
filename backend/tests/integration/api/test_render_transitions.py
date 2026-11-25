"""GET /api/v1/render/transitions com o FFmpeg do `ffmpeg.lock` (F3-T13, passo 2)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from autochannel.render.ffmpeg.transitions import TRANSITION_KINDS, clear_supported_cache


@pytest.fixture(autouse=True)
def _fresh_cache() -> Iterator[None]:
    clear_supported_cache()
    yield
    clear_supported_cache()


def test_lists_the_editor_presets_the_pinned_ffmpeg_supports(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/render/transitions")

    assert response.status_code == 200, response.text
    # o FFmpeg fixado tem todos os presets do editor, na ordem do seletor
    assert response.json() == {"kinds": list(TRANSITION_KINDS)}
