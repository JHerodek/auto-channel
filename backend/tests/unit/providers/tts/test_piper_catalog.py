import json
from pathlib import Path

import pytest

from autochannel.providers.tts.piper_catalog import exhibited, load_catalog

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/x/medium/"


def _write(tmp_path: Path, entries: list[dict[str, object]]) -> Path:
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({"voices": entries}), encoding="utf-8")
    return path


def _entry(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "pt_BR-x-medium",
        "language": "pt-BR",
        "model_url": HF + "a.onnx",
        "config_url": HF + "a.onnx.json",
        "sha256_model": None,
        "sha256_config": None,
        "size_mb": 10,
        "license_name": None,
        "license_url": None,
        "commercial_use_ok": None,
    }
    base.update(overrides)
    return base


def test_shipped_catalog_loads_and_exhibits_nothing_unvalidated() -> None:
    catalog = load_catalog()

    assert catalog
    assert exhibited(catalog) == []


def test_exhibited_voice_without_checksum_fails(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [_entry(commercial_use_ok=True, license_name="CC0", license_url="https://x.test/l")],
    )

    with pytest.raises(ValueError, match="sha256_model"):
        load_catalog(path)


def test_exhibited_voice_without_license_url_fails(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _entry(
                commercial_use_ok=True,
                sha256_model="a" * 64,
                sha256_config="b" * 64,
                license_name="CC0",
            )
        ],
    )

    with pytest.raises(ValueError, match="license_url"):
        load_catalog(path)


def test_url_outside_huggingface_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_entry(model_url="https://evil.test/a.onnx")])

    with pytest.raises(ValueError, match="fora do catálogo"):
        load_catalog(path)


def test_complete_voice_is_exhibited(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _entry(
                commercial_use_ok=True,
                sha256_model="a" * 64,
                sha256_config="b" * 64,
                license_name="CC0",
                license_url="https://x.test/l",
            )
        ],
    )

    assert [v.id for v in exhibited(load_catalog(path))] == ["pt_BR-x-medium"]


def test_voice_id_with_path_pieces_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_entry(id="../evil")])

    with pytest.raises(ValueError, match="id de voz inválido"):
        load_catalog(path)
