"""Aplica as migrações Alembic até `head` no banco configurado (DATABASE_URL).

Roda na subida (`autochannel serve`, container) para um banco novo já nascer com o schema.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[3]


def upgrade_to_head() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(cfg, "head")


def main() -> int:
    upgrade_to_head()
    print("Banco atualizado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
