"""Modelos Pydantic por namespace. Campos adicionais chegam nas tarefas das fases seguintes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AiSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["gemini", "openai_compat", "fake"] = "gemini"
    model: str = "gemini-flash-latest"
    temperature: float = 0.7
    # Limites reais do provedor: conferir no AI Studio (o Google não publica valor fixo por modelo).
    # Vazio = sem limite local.
    rpm: int | None = Field(default=None, ge=1)
    rpd: int | None = Field(default=None, ge=1)
    # Fallback compatível com OpenAI (usado quando o provedor principal está indisponível).
    fallback_base_url: str = ""
    fallback_model: str = ""


class VoiceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["edge", "piper", "fake"] = "edge"
    voice: str = ""
    speed: float = 1.0
    # Alinhamento de tempos por palavra para TTS sem tempos nativos (F1-T09).
    aligner: Literal["whisper", "fake"] = "whisper"
    # Portão de storyboard (F1-T14): pausa a produção para aprovar antes do áudio mestre.
    storyboard_gate: bool = False


class VideoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fps: int = 30
    resolution: Literal["720p", "1080p"] = "720p"


class VideoGenSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False


class RenderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: str = "veryfast"
    slots: int = 1
    # Encoder pedido; se não existir no FFmpeg fixado, cai para libx264 (F1-T12).
    encoder: Literal["libx264", "h264_nvenc", "h264_qsv", "h264_amf"] = "libx264"
    crf: int = Field(default=23, ge=0, le=51)


class StorageSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quota_gb: int = 20


class ScheduleSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str = "America/Sao_Paulo"
