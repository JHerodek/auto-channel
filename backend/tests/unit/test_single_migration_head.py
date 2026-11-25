"""O histórico de migrações tem uma cabeça só.

Duas branches que criam migrações a partir da mesma revisão (por exemplo, F4 e F5 em paralelo)
deixam duas cabeças depois do merge, e `alembic upgrade head` falha com "Multiple head revisions":
o app, que migra o banco ao subir, não inicia. Este teste pega isso antes do merge.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_migrations_have_exactly_one_head() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))

    heads = ScriptDirectory.from_config(cfg).get_heads()

    assert len(heads) == 1, (
        f"há {len(heads)} cabeças de migração: {sorted(heads)}. "
        "Crie uma migração de fusão: `uv run alembic merge -m '...' <cabeça1> <cabeça2>`."
    )
