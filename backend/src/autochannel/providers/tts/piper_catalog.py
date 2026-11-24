"""Catálogo das vozes Piper baixáveis (F2-T15, passo 2).

Só entra na lista exibida a voz com `commercial_use_ok` igual a `true`, e essa voz precisa ter
licença e SHA-256 preenchidos. Carregar um catálogo inconsistente falha alto, sem exibir nada.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("piper_catalog.json")
ALLOWED_HOST = "https://huggingface.co/"
VOICE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class PiperVoice:
    id: str
    language: str
    model_url: str
    config_url: str
    sha256_model: str | None
    sha256_config: str | None
    size_mb: int
    license_name: str | None
    license_url: str | None
    commercial_use_ok: bool | None


def _voice(raw: dict[str, Any]) -> PiperVoice:
    if not VOICE_ID.fullmatch(str(raw["id"])) or ".." in str(raw["id"]):
        raise ValueError(f"id de voz inválido: {raw['id']!r}")
    voice = PiperVoice(
        id=str(raw["id"]),
        language=str(raw["language"]),
        model_url=str(raw["model_url"]),
        config_url=str(raw["config_url"]),
        sha256_model=raw.get("sha256_model"),
        sha256_config=raw.get("sha256_config"),
        size_mb=int(raw["size_mb"]),
        license_name=raw.get("license_name"),
        license_url=raw.get("license_url"),
        commercial_use_ok=raw.get("commercial_use_ok"),
    )
    for url in (voice.model_url, voice.config_url):
        if not url.startswith(ALLOWED_HOST):
            raise ValueError(f"URL fora do catálogo permitido na voz {voice.id}: {url}")
    if voice.commercial_use_ok is True:
        missing = [
            name
            for name, value in (
                ("sha256_model", voice.sha256_model),
                ("sha256_config", voice.sha256_config),
                ("license_name", voice.license_name),
                ("license_url", voice.license_url),
            )
            if not value
        ]
        if missing:
            raise ValueError(f"voz {voice.id} exibível sem: {', '.join(missing)}")
    return voice


def load_catalog(path: Path = CATALOG_PATH) -> list[PiperVoice]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [_voice(entry) for entry in data["voices"]]


def exhibited(catalog: list[PiperVoice]) -> list[PiperVoice]:
    return [voice for voice in catalog if voice.commercial_use_ok is True]


def find(catalog: list[PiperVoice], voice_id: str) -> PiperVoice | None:
    return next((voice for voice in catalog if voice.id == voice_id), None)
