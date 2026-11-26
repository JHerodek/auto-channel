"""Capacidades do render para a UI (F3-T13, passo 2): transições do FFmpeg fixado."""

from fastapi import APIRouter
from pydantic import BaseModel

from autochannel.domain.errors import DomainError
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.transitions import supported_transitions

router = APIRouter(prefix="/render", tags=["render"])


class TransitionsOut(BaseModel):
    # presets do editor que o `xfade` do `ffmpeg.lock` tem, na ordem do seletor
    kinds: list[str]


@router.get("/transitions", response_model=TransitionsOut)
async def list_transitions() -> TransitionsOut:
    """Lê `ffmpeg -h filter=xfade` (uma vez por processo) e devolve só os presets suportados."""
    try:
        kinds = await supported_transitions()
    except RenderError as error:
        raise DomainError(
            code="render.ffmpeg_unavailable",
            title="FFmpeg indisponível",
            status=503,
            detail="Não foi possível consultar as transições do FFmpeg.",
        ) from error
    return TransitionsOut(kinds=list(kinds))
