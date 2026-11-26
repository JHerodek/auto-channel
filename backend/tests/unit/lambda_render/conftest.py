"""Põe `infra/lambda-render`, a pasta do `argcheck` e a do `signing` no caminho dos testes.

Feito no import do conftest (não numa fixture) porque o import dos módulos de teste vem antes.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LAMBDA_DIR = REPO / "infra" / "lambda-render"
ARGCHECK_DIR = REPO / "backend" / "src" / "autochannel" / "render" / "ffmpeg"
# `signing` é o mesmo arquivo que a imagem copia (F6-T03b): o handler o importa pelo nome curto.
SIGNING_DIR = REPO / "backend" / "src" / "autochannel" / "agent"

for _path in (str(LAMBDA_DIR), str(ARGCHECK_DIR), str(SIGNING_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)
