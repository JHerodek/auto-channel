"""Teste de fumaça do executável empacotado (F2-T02).

Sobe `autochannel-server.exe serve` com uma pasta de dados temporária, espera `/healthz`,
confere o banco, pede o encerramento pela API e checa que o processo sai.
Uso: `uv run python packaging/smoke.py` (depois de `pyinstaller packaging/autochannel.spec`).
"""

import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "dist" / "autochannel-server" / "autochannel-server.exe"
HEALTH_TIMEOUT_S = 30
EXIT_TIMEOUT_S = 15


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def request(url: str, method: str = "GET", token: str | None = None) -> int:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = urllib.request.Request(url, method=method, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0


def wait_for_health(base: str, proc: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"o processo saiu antes do /healthz (código {proc.returncode})")
        if request(f"{base}/healthz") == 200:
            return
        time.sleep(0.5)
    raise RuntimeError(f"/healthz não respondeu 200 em {HEALTH_TIMEOUT_S} s")


def main() -> int:
    if not EXE.is_file():
        print(f"Executável não encontrado: {EXE}. Rode o build do backend antes.")
        return 1

    workdir = Path(tempfile.mkdtemp(prefix="ac-smoke-"))
    data_dir = workdir / "instalacao" / "data"
    log_path = workdir / "server.log"
    token = secrets.token_urlsafe(32)  # 43 caracteres: passa a regra de 32 fora do dev
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PATH": os.environ.get("PATH", ""),
        "AUTOCHANNEL_DATA_DIR": str(data_dir),
        "AUTOCHANNEL_INSTANCE_TOKEN": token,
        "APP_MASTER_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
        "DEPLOY_PROFILE": "desktop",
    }
    proc: subprocess.Popen[bytes] | None = None
    try:
        with log_path.open("wb") as log:
            proc = subprocess.Popen(  # noqa: S603
                [str(EXE), "serve", "--port", str(port)],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=workdir,
            )
            wait_for_health(base, proc)

            db_file = data_dir / "autochannel.db"
            if not db_file.is_file():
                raise RuntimeError(f"banco não foi criado em {db_file}")

            # O lock do FFmpeg precisa estar no pacote (PyInstaller 6 usa `_internal/`).
            bundle = EXE.parent
            if not any((p / "ffmpeg.lock").is_file() for p in (bundle / "_internal", bundle)):
                raise RuntimeError("ffmpeg.lock não está dentro do pacote do backend")

            status = request(f"{base}/api/v1/system/shutdown", method="POST", token=token)
            if status != 202:
                raise RuntimeError(f"shutdown respondeu {status}, esperado 202")

            try:
                proc.wait(timeout=EXIT_TIMEOUT_S)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"o processo não saiu em {EXIT_TIMEOUT_S} s") from exc
        print(json.dumps({"port": port, "data_dir": str(data_dir)}))
        print("SMOKE OK")
        return 0
    except RuntimeError as exc:
        print(f"SMOKE FALHOU: {exc}")
        print(log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
        return 1
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
