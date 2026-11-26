import sys
from pathlib import Path

import pytest

LAMBDA_DIR = Path(__file__).resolve().parents[4] / "infra" / "lambda-render"


@pytest.fixture(autouse=True, scope="module")
def _lambda_on_path() -> None:
    """A imagem do Lambda é uma pasta própria, sem o pacote `autochannel`: importa dela direto."""
    sys.path.insert(0, str(LAMBDA_DIR))
    sys.path.insert(
        0, str(Path(__file__).resolve().parents[3] / "src" / "autochannel" / "render" / "ffmpeg")
    )
