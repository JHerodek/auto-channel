"""Insumos de uma cena para o compilador de segmento. Sem posição: o hash ignora a cena."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from autochannel.render.overlays import OverlayCue
from autochannel.render.timeline import SceneEntry, Transition


@dataclass(frozen=True)
class CueSpec:
    start_s: float
    end_s: float
    text: str


@dataclass(frozen=True)
class SceneSpec:
    clip_sha256: str
    clip_path: Path
    in_s: float
    motion: Literal["fit", "ken_burns"]
    frame_count: int
    fps: int
    clip_duration_s: float
    captions: tuple[CueSpec, ...] = field(default_factory=tuple)
    transition_in: Transition | None = None
    transition_out: Transition | None = None
    overlays: tuple[OverlayCue, ...] = field(default_factory=tuple)

    @property
    def loop(self) -> bool:
        """Trecho do clipe (do ponto de entrada ao fim) mais curto que a cena: repete em loop."""
        remaining = self.clip_duration_s - self.in_s
        return self.motion == "fit" and remaining < self.frame_count / self.fps

    @classmethod
    def from_entry(
        cls,
        entry: SceneEntry,
        *,
        clip_sha256: str,
        clip_path: Path,
        clip_duration_s: float,
        fps: int,
        overlays: tuple[OverlayCue, ...] = (),
    ) -> "SceneSpec":
        return cls(
            clip_sha256=clip_sha256,
            clip_path=clip_path,
            in_s=entry.clip.in_s,
            motion=entry.clip.motion,
            frame_count=entry.frame_count,
            fps=fps,
            clip_duration_s=clip_duration_s,
            captions=tuple(CueSpec(c.start_s, c.end_s, c.text) for c in entry.captions),
            transition_in=entry.transition_in,
            transition_out=entry.transition_out,
            overlays=overlays,
        )
