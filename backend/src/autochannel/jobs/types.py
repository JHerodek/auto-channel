"""Tipos da fila de jobs (ARQUITETURA §4.3). O relógio vem de `autochannel.db.base.utcnow`."""

from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "queued"
    LEASED = "leased"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD = "dead"
    CANCELLED = "cancelled"


class Capability(StrEnum):
    IO = "io"
    FFMPEG = "ffmpeg"
    GPU = "gpu"
