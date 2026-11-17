"""Linha de comando: `autochannel serve` e `autochannel reset-login` (ADR-012)."""

import argparse
import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.auth.service import reset_login
from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.server import LOCAL_HOST, serve


async def _reset_login_async(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            await reset_login(session)
            await session.commit()
    finally:
        await engine.dispose()


def reset_login_command(database_url: str) -> int:
    asyncio.run(_reset_login_async(database_url))
    print("Login desligado.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autochannel")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve_parser = subparsers.add_parser("serve", help="inicia a API local")
    serve_parser.add_argument("--host", default=LOCAL_HOST)
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--reload", action="store_true", help="recarrega ao salvar (dev)")
    subparsers.add_parser("reset-login", help="desliga o login local (sem senha)")
    args = parser.parse_args(argv)
    if args.command == "reset-login":
        return reset_login_command(get_settings().database_url)
    serve(host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
