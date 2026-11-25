"""URL pública temporária de **um** arquivo (F5-T06): fallback quando a rede exige URL pública.

Segurança primeiro: é o único ponto em que o app aceita tráfego de fora. Por isso:
- o servidor só serve **um** arquivo, do storage do app (`LocalStorage` recusa outro caminho);
- o caminho leva um token aleatório de 256 bits (`secrets.token_urlsafe(32)`); qualquer outro → 404;
- só GET e HEAD (outros → 405), com `Range` para retomadas;
- expira em 15 min (relógio injetado) ou quando o download completo é entregue; depois, 404;
- sem log do token, nome do download sanitizado, e um arquivo ativo por vez.

O túnel real (ex.: `cloudflared`) não existe neste código: a porta e o `FakeTunnelProvider` são o
que há até a Etapa final, e o fallback fica **desligado** sem túnel configurado.
"""

import asyncio
import contextlib
import re
import secrets
import threading
from collections.abc import Awaitable, Callable, Iterator, MutableMapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import uvicorn

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import RetryableError
from autochannel.storage.local import LocalStorage

TOKEN_BYTES = 32
TTL = timedelta(minutes=15)
CHUNK_BYTES = 64 * 1024
MAX_NAME_CHARS = 80

Clock = Callable[[], datetime]
Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]

_active = threading.Lock()  # um arquivo ativo por vez, em todo o processo


class TunnelProvider(Protocol):
    async def open(self, local_port: int) -> str: ...  # devolve a URL base pública (https)

    async def close(self) -> None: ...


class FakeTunnelProvider:
    """Túnel de teste: não abre nada, só registra as chamadas."""

    def __init__(self) -> None:
        self.opened: list[int] = []
        self.closed = 0

    async def open(self, local_port: int) -> str:
        self.opened.append(local_port)
        return "https://example.invalid"

    async def close(self) -> None:
        self.closed += 1


def safe_download_name(name: str) -> str:
    """Nome seguro para a URL e para o cabeçalho: sem separadores, sem caracteres estranhos."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "video.mp4"
    return cleaned[:MAX_NAME_CHARS]


def _parse_range(header: str, size: int) -> tuple[int, int] | None:
    # Até 19 dígitos: números gigantes (DoS na conversão) viram 416, nunca erro 500.
    match = re.fullmatch(r"bytes=([0-9]{0,19})-([0-9]{0,19})", header.strip())
    if not match or (match.group(1) == "" and match.group(2) == ""):
        return None
    try:
        first, last = match.group(1), match.group(2)
        if first == "":  # sufixo: os últimos N bytes
            if int(last) == 0:
                return None
            length = min(int(last), size)
            return max(size - length, 0), size - 1
        start = int(first)
        end = int(last) if last else size - 1
    except ValueError:
        return None
    end = min(end, size - 1)
    if start > end or start >= size:
        return None
    return start, end


class OneFileServer:
    """Aplicação ASGI que serve um único arquivo por um único caminho com token."""

    def __init__(
        self, file_path: Path, *, clock: Clock | None = None, ttl: timedelta = TTL
    ) -> None:
        self._file = file_path
        self._clock = clock or (lambda: datetime.now(UTC))
        self.token = secrets.token_urlsafe(TOKEN_BYTES)
        self.file_name = safe_download_name(file_path.name)
        self.path = f"/{self.token}/{self.file_name}"
        self.expires_at = self._clock() + ttl
        self.completed = False
        self.closed = False
        self._delivered: list[tuple[int, int]] = []  # intervalos [início, fim) já entregues

    def _mark_delivered(self, start: int, end: int, size: int) -> None:
        """Soma os bytes entregues (união de intervalos); repetir uma faixa não conta de novo."""
        merged: list[tuple[int, int]] = []
        for lo, hi in sorted([*self._delivered, (start, end)]):
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        self._delivered = merged
        if merged and merged[0] == (0, size):
            self.completed = True  # o arquivo inteiro foi entregue: o token não vale mais

    def _live(self) -> bool:
        return not self.closed and not self.completed and self._clock() < self.expires_at

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        method = str(scope.get("method", "GET")).upper()
        if method not in ("GET", "HEAD"):
            await _respond(send, 405, b"")
            return
        requested = str(scope.get("path")).encode("utf-8", "surrogatepass")
        if not self._live() or not secrets.compare_digest(requested, self.path.encode("utf-8")):
            await _respond(send, 404, b"")
            return
        size = self._file.stat().st_size
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        span = _parse_range(headers.get("range", ""), size) if "range" in headers else (0, size - 1)
        if span is None:
            await _respond(send, 416, b"", extra=[(b"content-range", f"bytes */{size}".encode())])
            return
        start, end = span
        status = 206 if "range" in headers else 200
        extra = [
            *NO_CACHE,
            (b"content-type", b"video/mp4"),
            (b"content-length", str(end - start + 1).encode()),
            (b"accept-ranges", b"bytes"),
            (b"content-disposition", f'attachment; filename="{self.file_name}"'.encode()),
        ]
        if status == 206:
            extra.append((b"content-range", f"bytes {start}-{end}/{size}".encode()))
        await send({"type": "http.response.start", "status": status, "headers": extra})
        if method == "HEAD":
            await send({"type": "http.response.body", "body": b""})
            return
        with self._file.open("rb") as source:
            source.seek(start)
            remaining = end - start + 1
            position = start
            while remaining > 0:
                if not self._live():  # expirou durante o download: para no meio
                    break
                chunk = source.read(min(CHUNK_BYTES, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                await send(
                    {"type": "http.response.body", "body": chunk, "more_body": remaining > 0}
                )
                # Só conta depois que o `send` voltou sem erro (entrega confirmada).
                self._mark_delivered(position, position + len(chunk), size)
                position += len(chunk)


NO_CACHE: list[tuple[bytes, bytes]] = [
    (b"cache-control", b"no-store, private"),
    (b"cdn-cache-control", b"no-store"),  # o túnel/CDN não pode guardar o vídeo
]


async def _respond(
    send: Send, status: int, body: bytes, extra: list[tuple[bytes, bytes]] | None = None
) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-length", str(len(body)).encode()),
                *NO_CACHE,
                *(extra or []),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class PublicUrlSession:
    """Um arquivo do storage, exposto por um túnel enquanto o envio acontece."""

    def __init__(self, tunnel: TunnelProvider, server: OneFileServer) -> None:
        self.tunnel = tunnel
        self.server = server
        self.url: str | None = None
        self._listener: uvicorn.Server | None = None
        self._listener_task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> str:
        if not _active.acquire(blocking=False):
            raise RetryableError(
                "temp_url.busy", "já existe um arquivo sendo enviado por URL temporária"
            )
        try:
            self._listener, self._listener_task, port = await _serve_on_loopback(self.server)
            base = await self.tunnel.open(local_port=port)
        except BaseException:
            with contextlib.suppress(Exception):
                await self.tunnel.close()  # um processo pode ter subido antes da falha
            await self._stop_listener()
            _active.release()
            raise
        self.url = f"{base}{self.server.path}"
        return self.url

    async def __aexit__(self, *exc: object) -> None:
        try:
            self.server.closed = True
            await self.tunnel.close()
        finally:
            await self._stop_listener()
            _active.release()

    async def _stop_listener(self) -> None:
        """Encerra só o listener deste arquivo: nunca a API, que roda em outro servidor."""
        listener, task = self._listener, self._listener_task
        if listener is None or task is None:
            return
        listener.should_exit = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(task, timeout=5)
        self._listener = None
        self._listener_task = None


class _SignalFreeServer(uvicorn.Server):
    """Listener embutido: não instala handlers de sinal, que são do processo da API."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


async def _serve_on_loopback(app: Any) -> tuple[uvicorn.Server, asyncio.Task[None], int]:
    """Sobe o arquivo em 127.0.0.1, porta efêmera, sem log de acesso (o caminho tem o token)."""
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, log_level="warning", access_log=False, lifespan="off"
    )
    listener = _SignalFreeServer(config)
    task = asyncio.create_task(listener.serve())
    for _ in range(500):  # até ~5 s
        if listener.started:
            break
        if task.done():
            break
        await asyncio.sleep(0.01)
    if not listener.started:
        listener.should_exit = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(task, timeout=5)
        raise RetryableError("temp_url.listen", "não foi possível abrir o servidor local")
    socket = listener.servers[0].sockets[0]
    return listener, task, int(socket.getsockname()[1])


def open_public_url(
    storage_root: Path, key: str, tunnel: TunnelProvider, *, clock: Clock | None = None
) -> PublicUrlSession:
    """Abre a sessão para um arquivo do storage. Chave inválida ou fora da raiz → `DomainError`."""
    path = LocalStorage(storage_root).local_path(key)
    if not path.is_file():
        raise DomainError(code="temp_url.missing_file", title="Arquivo não encontrado", status=404)
    return PublicUrlSession(tunnel, OneFileServer(path, clock=clock))
