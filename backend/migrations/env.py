import asyncio
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.engine.url import make_url

import autochannel.db.models  # noqa: F401  (registra as tabelas no metadata)
from autochannel.config import get_settings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    # Sem desativar os loggers existentes: a migração roda dentro do processo da API.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# A URL vem das Settings (variável DATABASE_URL), não do alembic.ini.
# O reparo (F2-T11) passa a URL explicitamente em `config.attributes`.
database_url = config.attributes.get("database_url") or get_settings().database_url

_url = make_url(database_url)
if _url.drivername.startswith("sqlite") and _url.database not in (None, "", ":memory:"):
    # Garante a pasta do arquivo SQLite (ex.: ./data/autochannel.db).
    Path(_url.database or "").parent.mkdir(parents=True, exist_ok=True)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (gera SQL sem conectar)."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Usa o engine da aplicação (PRAGMAs WAL e foreign_keys) e associa a conexão ao Alembic."""
    connectable = create_engine(database_url)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
