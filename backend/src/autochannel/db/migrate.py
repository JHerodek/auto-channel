"""Aplica as migrações Alembic até `head` no banco configurado (DATABASE_URL).

Roda na subida (`autochannel serve`, container e desktop) para um banco novo já nascer com o
schema. No executável empacotado (PyInstaller), os recursos ficam em `sys._MEIPASS`.
"""

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[3]


def resource_path(relative: str) -> Path:
    """Caminho de um recurso do backend: na fonte, em `backend/`; empacotado, em `_MEIPASS`."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / relative  # type: ignore[attr-defined]
    return BACKEND_DIR / relative


def upgrade_to_head(database_url: str | None = None) -> None:
    cfg = Config(str(resource_path("alembic.ini")))
    cfg.set_main_option("script_location", str(resource_path("migrations")))
    if database_url is not None:
        cfg.attributes["database_url"] = database_url
    command.upgrade(cfg, "head")


def main() -> int:
    upgrade_to_head()
    print("Banco atualizado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
