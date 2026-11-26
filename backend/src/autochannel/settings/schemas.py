"""Modelos Pydantic por namespace. Campos adicionais chegam nas tarefas das fases seguintes."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

# Tempo máximo de um job de vídeo por IA (minutos); `timeout_min` fica abaixo disso.
JOB_TIMEOUT_MIN = 60  # = job_timeout_seconds (3600) do worker
_READ_ONLY_ALIASES = frozenset({"price_per_second_usd", "monthly_cap_usd"})


class AiSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["gemini", "openai_compat", "fake"] = "gemini"
    model: str = "gemini-flash-latest"
    temperature: float = 0.7
    # Teto LOCAL conservador, escolhido pelo projeto (NÃO é cota oficial do Google): o Google não
    # publica números fixos do Free Tier (a doc manda consultar o AI Studio,
    # https://aistudio.google.com/docs/rate-limits). Confira o seu limite real no AI Studio e
    # ajuste. Vazio = sem limite local.
    rpm: int | None = Field(default=5, ge=1)
    rpd: int | None = Field(default=100, ge=1)
    # Reserva própria compatível com OpenAI (exige chave 'openai_compat' cadastrada).
    fallback_base_url: str = ""
    fallback_model: str = ""
    # Imagem por IA (F3-T09): desligada por padrão. Modelo e preço são confirmados pelo usuário
    # na Etapa final (conta paga); o preço padrão é só uma estimativa para o teto de orçamento.
    image_enabled: bool = False
    image_model: str = ""
    image_price_usd: float = Field(default=0.04, ge=0)
    # Reservas usadas, nesta ordem, quando o Gemini estoura a cota (429) ou fica indisponível.
    # OVHcloud AI Endpoints: API compatível com OpenAI; acesso anônimo existe, limitado a
    # 2 req/min por IP e por modelo (docs.ovhcloud.com, "AI Endpoints - Getting started").
    # Chave opcional (provedor 'ovh_ai_endpoints'): com chave o limite é bem maior.
    reserve_ovh_enabled: bool = True
    reserve_ovh_base_url: str = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"
    reserve_ovh_model: str = "gpt-oss-120b"
    # Kilo Gateway: a doc oficial (https://kilo.ai/docs/gateway/authentication) permite acesso
    # SEM chave apenas a modelos gratuitos (ID terminado em ':free'), limitado a 200 req/h por IP;
    # os demais exigem chave (provedor 'kilo'). Os modelos gratuitos mudam (kilo.ai/models) e podem
    # registrar prompts, por isso fica desligado e sem modelo por padrão.
    reserve_kilo_enabled: bool = False
    reserve_kilo_base_url: str = "https://ai-gateway.kilo.ai/api/v1"
    reserve_kilo_model: str = ""


class VoiceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["edge", "piper", "fake"] = "edge"
    voice: str = ""
    speed: float = 1.0
    # Alinhamento de tempos por palavra para TTS sem tempos nativos (F1-T09).
    aligner: Literal["whisper", "fake"] = "whisper"
    # Portão de storyboard (F1-T14): pausa a produção para aprovar antes do áudio mestre.
    storyboard_gate: bool = False


StockName = Literal["pexels", "pixabay"]


def _default_stock_order() -> list[StockName]:
    return ["pexels", "pixabay"]


class VideoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fps: int = 30
    resolution: Literal["720p", "1080p"] = "720p"
    # Trilha opcional (asset kind=music) e volume dela sob a narração (F1-T16).
    music_asset_id: str = ""
    music_volume: float = Field(default=0.25, ge=0, le=1)
    # Reenquadramento do Short 9:16 (F3-T01): fundo borrado (padrão) ou corte central.
    vertical_mode: Literal["blur_bg", "crop_center"] = "blur_bg"
    # Ordem de consulta dos bancos de mídia (F3-T09); o que não estiver na lista vai ao fim.
    stock_order: list[StockName] = Field(default_factory=_default_stock_order)


class AudioSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Alvo de loudness integrado (EBU R128) do áudio mestre (F1-T16).
    loudness_lufs: float = Field(default=-14.0, ge=-30, le=-5)


class VeoSettings(BaseModel):
    """Veo (F3-T23). O nome do modelo vem do usuário: o oficial muda, então começa vazio."""

    model_config = ConfigDict(extra="forbid")

    model: str = ""
    resolution: Literal["720p", "1080p"] = "720p"
    aspect: Literal["16:9", "9:16"] = "16:9"
    clip_seconds: int = Field(default=5, ge=1, le=8)
    audio: bool = False
    # Preço por segundo: fonte única do custo do Veo (estimativa, UI e gasto). Zero esconderia o
    # custo, então precisa ser positivo.
    price_per_second_usd: float = Field(default=0.05, gt=0)
    max_seconds_per_production: int = Field(default=10, ge=1)
    monthly_cap_usd: float = Field(default=5.0, ge=0)


class ComfyUISettings(BaseModel):
    """ComfyUI local (F3-T24): URL, workflow versionado e resolução. Remoto: opção explícita."""

    model_config = ConfigDict(extra="forbid")

    url: str = "http://127.0.0.1:8188"
    workflow: str = "wan22_5b_t2v@v1"
    resolution: Literal["720p", "1080p"] = "720p"
    allow_remote: bool = False


class VideoGenSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Vídeo por IA vem desligado. Veo é pago: custo estimado e teto mensal são obrigatórios.
    enabled: bool = False
    preferred: list[str] = Field(default_factory=list)  # ordem de escolha: "comfyui", "veo"
    # Seções (`hook`, `summary`, `cta`...) que a regra automática pode trocar por vídeo de IA
    # (F3-T27). O Veo só entra sozinho com `auto_paid` ligado (gasta dinheiro).
    auto_scenes: list[str] = Field(default_factory=lambda: ["hook"])
    auto_paid: bool = False
    # Precisa ser menor que o tempo do job (`JOB_TIMEOUT_MIN`), senão o job é derrubado antes do
    # cancelamento no provedor.
    timeout_min: int = Field(default=15, ge=1, le=JOB_TIMEOUT_MIN - 1)
    veo: VeoSettings = Field(default_factory=VeoSettings)
    comfyui: ComfyUISettings = Field(default_factory=ComfyUISettings)

    @model_validator(mode="before")
    @classmethod
    def _drop_read_only_aliases(cls, data: Any) -> Any:
        """Os aliases de leitura (`price_per_second_usd`, `monthly_cap_usd`) vêm de `veo`."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k not in _READ_ONLY_ALIASES}
        return data

    @computed_field  # type: ignore[prop-decorator]
    @property
    def price_per_second_usd(self) -> float:
        """Só leitura (compatibilidade com a UI): o valor editável é `veo.price_per_second_usd`."""
        return self.veo.price_per_second_usd

    @computed_field  # type: ignore[prop-decorator]
    @property
    def monthly_cap_usd(self) -> float:
        """Só leitura: o teto editável é `veo.monthly_cap_usd`."""
        return self.veo.monthly_cap_usd

    @model_validator(mode="after")
    def _veo_needs_a_model(self) -> "VideoGenSettings":
        if self.enabled and "veo" in self.preferred and not self.veo.model.strip():
            raise ValueError("informe o nome do modelo Veo para usá-lo")
        return self


class RenderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: str = "veryfast"
    slots: int = 1
    # Encoder pedido; se não existir no FFmpeg fixado, cai para libx264 (F1-T12).
    encoder: Literal["libx264", "h264_nvenc", "h264_qsv", "h264_amf"] = "libx264"
    crf: int = Field(default=23, ge=0, le=51)
    # Teto mensal de GB-s do Lambda (F6-T03b). Folga sob o always free (ARQUITETURA §2.4).
    lambda_monthly_gb_s: float = Field(default=300_000.0, ge=0)
    # Segmentos simultâneos no Lambda (ARQUITETURA §2.4: padrão 5).
    lambda_max_concurrency: int = Field(default=5, ge=1, le=50)


class StorageSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quota_gb: int = 20


class ScheduleSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str = "America/Sao_Paulo"


class StrategySettings(BaseModel):
    """Estratégia (F4-T04). `youtube_suggest` liga a fonte que usa `search.list` (100 unidades)."""

    model_config = ConfigDict(extra="forbid")

    youtube_suggest: bool = False
    # Limites do estágio do YPP (F4-T07): a conferência na página oficial está pendente.
    ypp_subscribers: int = Field(default=1000, ge=1)
    ypp_watch_hours_12m: int = Field(default=4000, ge=1)
    ypp_shorts_views_90d: int = Field(default=10_000_000, ge=1)


class RevenueSettings(BaseModel):
    """Receita (F4-T12). `default_fx_rate`: quantas unidades de `display_currency` valem 1 USD.
    A taxa é informada pelo usuário (sem consulta a câmbio); pré-preenche o formulário."""

    model_config = ConfigDict(extra="forbid")

    display_currency: Literal["USD", "BRL"] = "USD"
    default_fx_rate: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)
