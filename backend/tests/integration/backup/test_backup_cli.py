import json
import zipfile
from pathlib import Path

from autochannel import cli
from autochannel.db.migrate import upgrade_to_head


def _installation(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "storage").mkdir(parents=True)
    (data / "storage" / "roteiro.txt").write_text("texto", encoding="utf-8")
    upgrade_to_head(f"sqlite+aiosqlite:///{(data / 'autochannel.db').as_posix()}")
    return data


def test_backup_cli_writes_a_valid_zip_with_manifest(tmp_path: Path) -> None:
    data = _installation(tmp_path)
    out = tmp_path / "saida"

    assert cli.main(["backup", "--data-dir", str(data), "--out", str(out)]) == 0

    (zip_path,) = list(out.glob("autochannel-*.zip"))
    with zipfile.ZipFile(zip_path) as zf:
        assert zf.testzip() is None
        names = zf.namelist()
        manifest = json.loads(zf.read("manifest.json"))
    assert "autochannel.db" in names
    assert manifest["scope"] == "data"


def test_backup_cli_without_database_writes_nothing(tmp_path: Path) -> None:
    empty = tmp_path / "data"
    empty.mkdir()
    out = tmp_path / "saida"

    assert cli.main(["backup", "--data-dir", str(empty), "--out", str(out)]) == 1
    assert not out.exists()


def test_backup_cli_keeps_older_backups_in_the_user_folder(tmp_path: Path) -> None:
    data = _installation(tmp_path)
    out = tmp_path / "saida"
    out.mkdir()
    older = [out / f"autochannel-2020010{i}-000000.zip" for i in range(1, 8)]
    for path in older:
        path.write_bytes(b"antigo")

    assert cli.main(["backup", "--data-dir", str(data), "--out", str(out)]) == 0

    assert all(path.exists() for path in older)
