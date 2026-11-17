"""Confere se o contrato OpenAPI do frontend está em dia com o backend.

Uso: python scripts/check_openapi.py <openapi gerado> <frontend/openapi.json>
Se divergir, rode `pnpm gen:api` em frontend/ e commite o resultado.
"""

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    generated = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    committed = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    if generated != committed:
        print("frontend/openapi.json está desatualizado em relação ao backend.")
        print("Rode `pnpm gen:api` em frontend/ e commite o resultado.")
        return 1
    print("contrato OpenAPI em dia")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
