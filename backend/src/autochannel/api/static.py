"""Serve a SPA do frontend (build do Vite) a partir do backend (F2-T04).

No desktop o Electron abre `http://127.0.0.1:<porta>/`, e é o backend que entrega a SPA: ela e a
API ficam na mesma origem (sem CORS). A API continua com a CSP restrita do middleware; só as
respostas da SPA levam a CSP abaixo. A segurança (Host, Origin e token) vale para tudo, SPA inclusa.
"""

from pathlib import Path
from typing import Final

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

from autochannel.domain.errors import DomainError

SPA_CSP: Final = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)
# Caminhos que nunca caem no fallback da SPA: um erro de API tem que ser JSON, não HTML.
_API_PATHS: Final = ("api", "healthz")
_SPA_METHODS: Final = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def is_api_path(path: str) -> bool:
    return any(path == name or path.startswith(f"{name}/") for name in _API_PATHS)


def is_safe_spa_path(path: str) -> bool:
    """Confere o caminho pedido **antes** de qualquer acesso ao disco.

    No Windows, juntar a pasta da SPA com um caminho UNC (`//servidor/pasta/x`), com letra de
    unidade (`C:/x`) ou com barra invertida produz um caminho de rede ou absoluto, e só tocá-lo
    (`resolve`, `is_file`) já dispara uma conexão SMB que entrega o hash NTLM do usuário. Por isso
    nada com barra invertida, dois-pontos, NUL, barra inicial ou `..` passa.
    """
    if path == "":
        return True
    if "\\" in path or ":" in path or "\x00" in path or path.startswith("/"):
        return False
    return ".." not in path.split("/")


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def mount_spa(app: FastAPI, static_dir: Path) -> None:
    """Monta `/assets` e o fallback `GET /{path}` para o `index.html`.

    Deve ser chamada depois das rotas da API: o fallback só vê o que nenhuma rota atendeu.
    """
    root = static_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise SystemExit(f"AUTOCHANNEL_STATIC_DIR sem index.html: {static_dir}")

    def spa_file(path: Path) -> Response:
        return FileResponse(path, headers={"Content-Security-Policy": SPA_CSP})

    assets = root / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="spa-assets")

    @app.api_route("/{path:path}", methods=_SPA_METHODS, include_in_schema=False)
    async def spa_fallback(path: str, request: Request) -> Response:
        # Só GET/HEAD entregam a SPA; qualquer outro método, e qualquer rota de API que não
        # existe, é um 404 em JSON (e não o `index.html` nem um 405).
        if request.method not in ("GET", "HEAD") or is_api_path(path):
            raise DomainError(code="http.not_found", title="Não encontrado", status=404)
        if path == "" or not is_safe_spa_path(path):
            return spa_file(index)
        # Arquivo solto do build (favicon etc.), sem sair da pasta; o resto é rota da SPA.
        candidate = (root / path).resolve()
        if candidate.is_file() and _inside(root, candidate):
            return spa_file(candidate)
        return spa_file(index)
