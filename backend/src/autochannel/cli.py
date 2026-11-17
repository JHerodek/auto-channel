"""Linha de comando mínima: `autochannel serve`."""

import argparse

from autochannel.server import LOCAL_HOST, serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autochannel")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve_parser = subparsers.add_parser("serve", help="inicia a API local")
    serve_parser.add_argument("--host", default=LOCAL_HOST)
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--reload", action="store_true", help="recarrega ao salvar (dev)")
    args = parser.parse_args(argv)
    serve(host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
