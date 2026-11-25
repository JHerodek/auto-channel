"""Põe `infra/lambda-render` e a pasta do `argcheck` no caminho dos testes (F6-T03a).

Feito no import do conftest (não numa fixture) porque o import dos módulos de teste vem antes.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LAMBDA_DIR = REPO / "infra" / "lambda-render"
ARGCHECK_DIR = REPO / "backend" / "src" / "autochannel" / "render" / "ffmpeg"

for _path in (str(LAMBDA_DIR), str(ARGCHECK_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)
