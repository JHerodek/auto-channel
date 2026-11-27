import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./data/autochannel.db"
    app_master_key: SecretStr = SecretStr("")
    deploy_profile: str = "desktop"  # dev | desktop | hybrid (padrão seguro: sem token no log)
    port: int = Field(default=8000, validation_alias="AUTOCHANNEL_PORT")
    extra_hosts: str = Field(default="", validation_alias="AUTOCHANNEL_EXTRA_HOSTS")
    dev_origins: str = Field(default="", validation_alias="AUTOCHANNEL_DEV_ORIGINS")
    run_worker: bool = Field(default=True, validation_alias="AUTOCHANNEL_RUN_WORKER")
    storage_root: str = Field(default="data/storage", validation_alias="STORAGE_ROOT")
    # Storage principal é sempre local (ARQUITETURA §2.4). `s3` é recusado no startup (F6-T02).
    storage_backend: str = Field(default="local", validation_alias="STORAGE_BACKEND")
    # Área de troca do perfil hybrid (render/ com agentes e Lambda). Obrigatória só no hybrid.
    s3_bucket: str | None = Field(default=None, validation_alias="S3_BUCKET")
    # Pasta de dados da instalação (desktop: %APPDATA%\Auto-Channel\data). Quando definida,
    # banco e storage saem dela, a menos que venham explícitos.
    data_dir: str = Field(default="", validation_alias="AUTOCHANNEL_DATA_DIR")
    # Pasta do build do frontend. Quando definida, o backend serve a SPA (desktop, F2-T04).
    static_dir: str = Field(default="", validation_alias="AUTOCHANNEL_STATIC_DIR")

    # Raiz do site do relay HTTPS do OAuth (ADR-013), ex.: https://<usuario>.github.io/<repo>.
    # O `redirect_uri` de TikTok, Instagram e Facebook é `<raiz>/oauth/<rede>/`. Vazio: sem relay.
    oauth_relay_url: str = Field(default="", validation_alias="AUTOCHANNEL_OAUTH_RELAY_URL")

    # Ordem dos backends de render por segmento (F6-T03b): `inline`, `agent` ou `lambda`.
    # Vazio = padrão do perfil (ver `render.backends.routing.default_render_backends`).
    render_backends: str = Field(default="", validation_alias="RENDER_BACKENDS")
    # Perfil hybrid (F6-T05): domínio público atrás do Caddy, sem esquema, porta nem caminho.
    public_host: str = Field(default="", validation_alias="AUTOCHANNEL_PUBLIC_HOST")
    # Token de configuração de uso único do painel (vem do SSM no boot). Nunca vai à API.
    setup_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTOCHANNEL_SETUP_TOKEN"
    )
    # Lambda (só `hybrid`). O segredo do callback vem do ambiente; em produção o OpenTofu o preenche
    # a partir do parâmetro SSM SecureString (F6-T04b). Nunca vai ao banco nem à API.
    lambda_function_name: str = Field(default="", validation_alias="LAMBDA_FUNCTION_NAME")
    lambda_callback_url: str = Field(default="", validation_alias="LAMBDA_CALLBACK_URL")
    lambda_callback_secret: SecretStr = Field(
        default=SecretStr(""), validation_alias="LAMBDA_CALLBACK_SECRET"
    )
    lambda_callback_secret_param: str = Field(
        default="/auto-channel/lambda-callback-secret",
        validation_alias="LAMBDA_CALLBACK_SECRET_PARAM",
    )

    @model_validator(mode="after")
    def _derive_from_data_dir(self) -> "Settings":
        if not self.data_dir:
            return self
        base = Path(self.data_dir)
        if "database_url" not in self.model_fields_set:
            self.database_url = f"sqlite+aiosqlite:///{(base / 'autochannel.db').as_posix()}"
        if "storage_root" not in self.model_fields_set:
            self.storage_root = (base / "storage").as_posix()
        return self


class _SettingsWithoutDotenv(Settings):
    """Mesmas configurações, sem ler `.env` (perfil desktop, ver `get_settings`)."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore")


@dataclass(frozen=True)
class DataPaths:
    """Pastas da instalação. Logs e backups ficam ao lado da pasta de dados."""

    db: Path
    storage: Path
    logs: Path
    backups: Path
    exports: Path
    cache: Path


def data_paths(settings: Settings) -> DataPaths:
    base = Path(settings.data_dir) if settings.data_dir else Path("data")
    url = settings.database_url
    db = (
        Path(url.split("///", 1)[1])
        if url.startswith("sqlite") and "///" in url
        else base / "autochannel.db"
    )
    return DataPaths(
        db=db,
        storage=Path(settings.storage_root),
        logs=base.parent / "logs",
        backups=base.parent / "backups",
        exports=base / "exports",
        cache=base / "cache",
    )


def installation_paths(data_dir: Path) -> DataPaths:
    """Pastas de uma instalação a partir da pasta de dados, sem ler o ambiente (usado no reparo).

    Mesma regra de `data_paths` para o caso sem `STORAGE_ROOT` explícito.
    """
    return DataPaths(
        db=data_dir / "autochannel.db",
        storage=data_dir / "storage",
        logs=data_dir.parent / "logs",
        backups=data_dir.parent / "backups",
        exports=data_dir / "exports",
        cache=data_dir / "cache",
    )


def ensure_dirs(paths: DataPaths) -> None:
    """Cria as pastas da instalação (idempotente)."""
    for folder in (
        paths.db.parent,
        paths.storage,
        paths.logs,
        paths.backups,
        paths.exports,
        paths.cache,
    ):
        folder.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    # O Electron define DEPLOY_PROFILE=desktop no ambiente do backend. Nesse caso o app instalado
    # não lê nenhum `.env` (o do diretório atual poderia ser plantado para afrouxar Host/Origin
    # ou trocar o banco). No desenvolvimento, sem a variável no ambiente, o `.env` continua valendo.
    if os.environ.get("DEPLOY_PROFILE") == "desktop":
        return _SettingsWithoutDotenv()
    return Settings()
