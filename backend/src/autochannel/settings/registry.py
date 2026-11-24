"""Registro de namespaces e dos escopos aceitos por cada um (MODELO-DADOS §2.2)."""

from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from autochannel.settings.schemas import (
    AiSettings,
    AudioSettings,
    RenderSettings,
    RevenueSettings,
    ScheduleSettings,
    StorageSettings,
    StrategySettings,
    VideoGenSettings,
    VideoSettings,
    VoiceSettings,
)


class Scope(StrEnum):
    GLOBAL = "global"
    PROJECT = "project"
    PRODUCTION = "production"


@dataclass(frozen=True)
class NamespaceSpec:
    name: str
    model: type[BaseModel]
    scopes: frozenset[Scope]


REGISTRY: dict[str, NamespaceSpec] = {}


def register(spec: NamespaceSpec) -> None:
    if spec.name in REGISTRY:
        raise ValueError(f"namespace já registrado: {spec.name}")
    REGISTRY[spec.name] = spec


_ALL = frozenset({Scope.GLOBAL, Scope.PROJECT, Scope.PRODUCTION})
_GLOBAL_PROJECT = frozenset({Scope.GLOBAL, Scope.PROJECT})

register(NamespaceSpec("ai", AiSettings, _ALL))
register(NamespaceSpec("voice", VoiceSettings, _ALL))
register(NamespaceSpec("video", VideoSettings, _ALL))
register(NamespaceSpec("video_gen", VideoGenSettings, _GLOBAL_PROJECT))
register(NamespaceSpec("render", RenderSettings, frozenset({Scope.GLOBAL})))
register(NamespaceSpec("storage", StorageSettings, frozenset({Scope.GLOBAL})))
register(NamespaceSpec("schedule", ScheduleSettings, _GLOBAL_PROJECT))
register(NamespaceSpec("audio", AudioSettings, _GLOBAL_PROJECT))
register(NamespaceSpec("strategy", StrategySettings, _GLOBAL_PROJECT))
register(NamespaceSpec("revenue", RevenueSettings, _GLOBAL_PROJECT))
