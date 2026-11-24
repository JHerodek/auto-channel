"""Vozes Piper: catálogo, instalação com aceite da licença e remoção (F2-T15, passo 4)."""

from pathlib import Path

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, StrictBool

from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.config import data_paths, get_settings
from autochannel.db.base import utcnow
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.providers.tts.piper_catalog import exhibited, find, load_catalog
from autochannel.providers.tts.piper_download import DOWNLOAD_RATE_KEY, VOICE_DOWNLOAD_JOB

router = APIRouter(prefix="/voices", tags=["voices"])


class VoiceOut(BaseModel):
    id: str
    language: str
    size_mb: int
    license_name: str
    license_url: str
    installed: bool


class CatalogOut(BaseModel):
    items: list[VoiceOut]


class InstallIn(BaseModel):
    accepted_license: StrictBool


def _voices_dir() -> Path:
    return data_paths(get_settings()).db.parent / "voices"


def _installed(voice_id: str) -> bool:
    return (_voices_dir() / f"{voice_id}.onnx").is_file()


@router.get("/catalog", response_model=CatalogOut)
async def get_catalog() -> CatalogOut:
    """Só as vozes com uso comercial confirmado (`commercial_use_ok` verdadeiro)."""
    items = [
        VoiceOut(
            id=voice.id,
            language=voice.language,
            size_mb=voice.size_mb,
            license_name=voice.license_name or "",
            license_url=voice.license_url or "",
            installed=_installed(voice.id),
        )
        for voice in exhibited(load_catalog())
    ]
    return CatalogOut(items=items)


@router.post("/{voice_id}/actions/install", status_code=202)
async def install_voice(
    voice_id: str, body: InstallIn, request: Request, session: SessionDep
) -> dict[str, str]:
    """Instala a voz. Exige o aceite da licença, que fica registrado na auditoria."""
    if body.accepted_license is not True:
        raise DomainError(
            code="voice.license_required",
            title="Licença não aceita",
            status=422,
            detail="Leia a licença da voz e marque o aceite antes de baixar.",
        )
    voice = find(exhibited(load_catalog()), voice_id)
    if voice is None:
        raise DomainError(code="voice.not_found", title="Voz não encontrada", status=404)
    await audit_request(
        session,
        request,
        action="voice.license_accepted",
        entity="voice",
        entity_id=voice.id,
        after={"license_name": voice.license_name, "license_url": voice.license_url},
    )
    job = await enqueue(
        session,
        VOICE_DOWNLOAD_JOB,
        {"voice_id": voice.id, "accepted_license": True},
        now=utcnow(),
        rate_key=DOWNLOAD_RATE_KEY,
        idempotency_key=f"{VOICE_DOWNLOAD_JOB}:{voice.id}",
    )
    return {"job_id": str(job.id)}


@router.delete("/{voice_id}", status_code=204)
async def remove_voice(voice_id: str, request: Request, session: SessionDep) -> Response:
    """Remove o modelo instalado (o catálogo continua igual)."""
    if find(load_catalog(), voice_id) is None:
        raise DomainError(code="voice.not_found", title="Voz não encontrada", status=404)
    folder = _voices_dir()
    removed: list[str] = []
    for name in (f"{voice_id}.onnx", f"{voice_id}.onnx.json"):
        target = folder / name
        if target.is_file():
            target.unlink()
            removed.append(name)
    await audit_request(
        session,
        request,
        action="voice.remove",
        entity="voice",
        entity_id=voice_id,
        after={"removed": removed},
    )
    return Response(status_code=204)
