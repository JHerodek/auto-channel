"""Pacote de diagnóstico sem segredos (F2-T12, passo 2).

O zip leva só: versões, o resultado do diagnóstico, os últimos logs (com segredos e o nome do
usuário trocados) e totais por pasta. Nunca entram o banco, as credenciais, a KEK, o token nem o
texto de roteiros ou narrações. Essa lista é a construção do pacote, não um filtro depois.
"""

import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

TAIL_LINES = 2000
SECRET_KEYS = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|dek|kek)"
    r"(\"?'?\s*[:=]\s*\"?'?)([^\"'\s,}\]]+)"
)
LOG_NAMES = ("app.log", "backend.log")


def scrub_text(text: str, username: str, home: str) -> str:
    """Troca valores de chaves sensíveis, o caminho do perfil e o nome do usuário."""
    scrubbed = SECRET_KEYS.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
    if home:
        scrubbed = scrubbed.replace(home, "%USERPROFILE%")
    if username:
        scrubbed = scrubbed.replace(username, "<usuario>")
    return scrubbed


def _tail(path: Path) -> str:
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-TAIL_LINES:]) + "\n"


def _folder_totals(folders: dict[str, Path]) -> dict[str, dict[str, int]]:
    """Tamanho e quantidade de arquivos por pasta, sem nomes de arquivo."""
    totals: dict[str, dict[str, int]] = {}
    for label, folder in folders.items():
        files = [p for p in folder.rglob("*") if p.is_file()] if folder.is_dir() else []
        totals[label] = {"arquivos": len(files), "bytes": sum(p.stat().st_size for p in files)}
    return totals


def build_bundle(
    *,
    out_dir: Path,
    now: datetime,
    logs_dir: Path,
    folders: dict[str, Path],
    steps: list[dict[str, str]],
    versions: dict[str, str],
    counts: dict[str, Any],
    username: str,
    home: str,
) -> Path:
    """Gera `diagnostico-AAAAMMDD-HHMMSS.zip` em `out_dir` e devolve o caminho."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"diagnostico-{now:%Y%m%d-%H%M%S}.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("versoes.json", json.dumps(versions, ensure_ascii=False, indent=2))
        zf.writestr("diagnostico.json", json.dumps(steps, ensure_ascii=False, indent=2))
        zf.writestr("pastas.json", json.dumps(_folder_totals(folders), indent=2))
        zf.writestr("contagens.json", json.dumps(counts, ensure_ascii=False, indent=2))
        for name in LOG_NAMES:
            text = scrub_text(_tail(logs_dir / name), username, home)
            zf.writestr(f"logs/{name}", text)
    return target
