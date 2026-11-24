"""Timeline JSON (versão 1), o documento que o render consome.

A timeline é congelada no `renders` antes de qualquer segmento ser compilado. O hash é o SHA-256
do JSON canônico (chaves ordenadas, sem espaços), então a mesma timeline sempre dá o mesmo hash.
"""

import hashlib
import json
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimelineProfile(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: int = Field(gt=0)


class TextItem(_Strict):
    """Texto sobreposto na timeline, em quadros globais (F3-T12). Preset vem do brand kit."""

    id: str = Field(min_length=1)
    start_frame: int = Field(ge=0)
    frame_count: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=80)
    preset: Literal["title", "lower_third", "caption_top"]


class TimelineAudio(_Strict):
    asset_id: uuid.UUID
    duration_s: float = Field(ge=0)
    # trecho do mestre ("renderizar trecho", F3-T21): início e duração em segundos exatos
    cut_start_s: float = Field(default=0.0, ge=0)
    cut_duration_s: float | None = Field(default=None, ge=0)


class Caption(_Strict):
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def _ends_after_start(self) -> "Caption":
        if self.end_s < self.start_s:
            raise ValueError("a legenda termina antes de começar")
        return self


class Clip(_Strict):
    asset_id: uuid.UUID
    in_s: float = Field(ge=0)
    # `fit` para vídeo (encaixa na tela); `ken_burns` para imagem (zoom lento, parâmetros fixos).
    motion: Literal["fit", "ken_burns"]
    # quadros do início da cena já consumidos por um trecho aparado (F3-T21): desloca legendas e
    # o zoom do Ken Burns, para que o trecho bata com o mesmo quadro do render final
    head_frames: int = Field(default=0, ge=0)
    # quadros totais da cena (base do zoom do Ken Burns); None = quadros do próprio segmento
    zoom_total_frames: int | None = Field(default=None, ge=1)


class Transition(_Strict):
    # `cut` = sem junção; os demais viram segmento de junção com xfade (F3-T13).
    kind: Literal["cut", "fade", "fadeblack", "wipeleft", "slideleft", "dissolve"]
    duration_s: float = Field(ge=0)


class SceneEntry(_Strict):
    scene_id: uuid.UUID
    index: int = Field(ge=0)
    start_frame: int = Field(ge=0)
    frame_count: int = Field(ge=1)
    clip: Clip
    captions: list[Caption] = Field(default_factory=list)
    transition_in: Transition | None = None
    transition_out: Transition | None = None


class VideoCut(_Strict):
    """Recorte exato de quadros no vídeo montado (trecho com transição na borda, F3-T21).
    `encode_args` é o encoder do perfil que montou os segmentos (o mesmo do render final)."""

    offset_frames: int = Field(ge=0)
    frames: int = Field(ge=1)
    encode_args: list[str] = Field(default_factory=list)


class Timeline(_Strict):
    version: Literal[1] = 1
    variant: Literal["long_16x9", "short_9x16"] = "long_16x9"
    profile: TimelineProfile
    audio: TimelineAudio
    video_cut: VideoCut | None = None
    scenes: list[SceneEntry]
    total_frames: int = Field(ge=0)
    texts: list[TextItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _scenes_are_contiguous(self) -> "Timeline":
        expected_start = 0
        for expected_index, scene in enumerate(self.scenes):
            if scene.index != expected_index:
                raise ValueError(f"cena com índice {scene.index} fora de ordem")
            if scene.start_frame != expected_start:
                raise ValueError(f"cena {expected_index} começa no quadro errado")
            expected_start += scene.frame_count
        if self.total_frames != expected_start:
            raise ValueError(
                f"total_frames={self.total_frames} difere da soma das cenas ({expected_start})"
            )
        return self


def canonical_json(timeline: Timeline) -> str:
    """JSON canônico: chaves ordenadas e sem espaços. Base do hash da timeline."""
    data = timeline.model_dump(mode="json")
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def timeline_hash(timeline: Timeline) -> str:
    return hashlib.sha256(canonical_json(timeline).encode("utf-8")).hexdigest()
