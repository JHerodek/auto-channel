"""Exporta o contrato OpenAPI para o frontend gerar o cliente TS (`pnpm gen:api`)."""

import json
import sys
from pathlib import Path

from autochannel.api.main import create_app


def export_openapi(path: str) -> None:
    schema = create_app().openapi()
    Path(path).write_text(
        json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    export_openapi(sys.argv[1])
