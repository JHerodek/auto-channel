"""Escolha de arquivos e manifesto do backup (F2-T08, passo 2)."""

from datetime import UTC, datetime

import pytest

from autochannel.backup.manifest import (
    AssetRef,
    FileEntry,
    build_manifest,
    select_files,
)

ASSETS = [
    AssetRef("renders/final.mp4", "render", "permanent", "a" * 64, 100),
    AssetRef("thumbs/t1.jpg", "thumbnail", "permanent", "b" * 64, 10),
    AssetRef("segments/s1.mp4", "segment", "temporary", "c" * 64, 50),
    AssetRef("posters/p1.jpg", "poster", "temporary", "d" * 64, 5),
    AssetRef("music/trilha.mp3", "music", "until_published", "e" * 64, 70),
]


def test_escopo_data_deixa_de_fora_segmentos_e_posteres() -> None:
    keys = {a.key for a in select_files(ASSETS, "data")}
    assert keys == {"renders/final.mp4", "thumbs/t1.jpg", "music/trilha.mp3"}
    assert "segments/s1.mp4" not in keys


def test_escopo_full_leva_todo_o_storage() -> None:
    assert select_files(ASSETS, "full") == ASSETS


def test_escopo_desconhecido_e_recusado() -> None:
    with pytest.raises(ValueError, match="escopo"):
        select_files(ASSETS, "tudo")  # type: ignore[arg-type]


def test_manifesto_tem_formato_hashes_e_kek_fora() -> None:
    created = datetime(2026, 11, 19, 14, 30, 5, tzinfo=UTC)
    manifest = build_manifest(
        created_at=created,
        scope="data",
        db_sha256="f" * 64,
        files=[FileEntry("storage/thumbs/t1.jpg", "b" * 64, 10)],
        app_version="0.1.0",
    )
    assert manifest == {
        "format": 1,
        "app_version": "0.1.0",
        "alembic_revision": None,
        "missing": [],
        "created_at": "2026-11-19T14:30:05Z",
        "scope": "data",
        "db_sha256": "f" * 64,
        "files": [{"path": "storage/thumbs/t1.jpg", "sha256": "b" * 64, "size": 10}],
        "kek_included": False,
    }
