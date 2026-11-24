import zipfile
from datetime import UTC, datetime
from pathlib import Path

from autochannel.system.diagnostic_bundle import build_bundle

CANARY_KEY = "CANARY-key-123456"
CANARY_TOKEN = "CANARY-token-9999"  # noqa: S105 - canário de teste, não é credencial
CANARY_USER = "jmarc"


def _logs_with_canaries(logs: Path) -> None:
    logs.mkdir(parents=True)
    (logs / "backend.log").write_text(
        f'{{"event": "x", "api_key": "{CANARY_KEY}"}}\n'
        f"token={CANARY_TOKEN} conectado\n"
        f"abriu C:\\Users\\{CANARY_USER}\\AppData\\Local\\Auto-Channel\n",
        encoding="utf-8",
    )
    (logs / "app.log").write_text(f"usuário {CANARY_USER} iniciou\n", encoding="utf-8")


def test_bundle_has_no_secrets_nor_the_user_name(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    _logs_with_canaries(logs)
    data = tmp_path / "data"
    (data / "storage").mkdir(parents=True)
    (data / "storage" / "video.mp4").write_bytes(b"x" * 100)
    (data / "autochannel.db").write_bytes(b"BANCO-COM-DADOS")
    (data / "kek.bin").write_bytes(b"KEK-CIFRADA")

    zip_path = build_bundle(
        out_dir=tmp_path / "saida",
        now=datetime(2026, 11, 23, 10, 0, 0, tzinfo=UTC),
        logs_dir=logs,
        folders={"storage": data / "storage"},
        steps=[{"step": "integridade", "status": "ok", "message": "banco íntegro"}],
        versions={"app": "0.1.0", "ffmpeg": "8.1.3"},
        counts={"projetos": 1},
        username=CANARY_USER,
        home=f"C:\\Users\\{CANARY_USER}",
    )

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        everything = "".join(zf.read(name).decode("utf-8", "replace") for name in names)
    assert "autochannel.db" not in names
    assert "kek.bin" not in names
    for secret in (CANARY_KEY, CANARY_TOKEN, CANARY_USER, "BANCO-COM-DADOS", "KEK-CIFRADA"):
        assert secret not in everything
    assert "%USERPROFILE%" in everything
    assert "***" in everything


def test_folder_totals_have_no_file_names(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "roteiro-secreto.txt").write_text("texto", encoding="utf-8")

    zip_path = build_bundle(
        out_dir=tmp_path / "saida",
        now=datetime(2026, 11, 23, 10, 0, 0, tzinfo=UTC),
        logs_dir=logs,
        folders={"storage": storage},
        steps=[],
        versions={},
        counts={},
        username="ana",
        home="",
    )

    with zipfile.ZipFile(zip_path) as zf:
        pastas = zf.read("pastas.json").decode("utf-8")
    assert "roteiro-secreto" not in pastas
    assert '"arquivos": 1' in pastas
