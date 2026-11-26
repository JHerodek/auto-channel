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
    # Pasta de dados da instalação (desktop: %APPDATA%\Auto-Channel\data). Quando definida,
    # banco e storage saem dela, a menos que venham explícitos.
    data_dir: str = Field(default="", validation_alias="AUTOCHANNEL_DATA_DIR")
    # Pasta do build do frontend. Quando definida, o backend serve a SPA (desktop, F2-T04).
    static_dir: str = Field(default="", validation_alias="AUTOCHANNEL_STATIC_DIR")
    # Armazenamento principal (sempre local, ARQUITETURA §2.4). `s3` é rejeitado no startup.
    storage_backend: str = Field(default="local", validation_alias="STORAGE_BACKEND")
    # Bucket da área de troca e do backup (só no perfil hybrid, F6-T02).
    s3_bucket: str = Field(default="", validation_alias="S3_BUCKET")
    # Segredo HMAC do callback do Lambda (F6-T03b). Vem do ambiente/SSM; nunca vai para o banco.
    lambda_callback_secret: str = Field(default="", validation_alias="LAMBDA_CALLBACK_SECRET")
    render_backends: str = Field(default="", validation_alias="RENDER_BACKENDS")
    setup_token: str = Field(default="", validation_alias="AUTOCHANNEL_SETUP_TOKEN")
    lambda_function_name: str = Field(default="", validation_alias="LAMBDA_FUNCTION_NAME")
    lambda_callback_url: str = Field(default="", validation_alias="LAMBDA_CALLBACK_URL")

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


DEFAULT_BACKENDS_BY_PROFILE: dict[str, tuple[str, ...]] = {
    "hybrid": ("agent", "lambda", "inline"),
}


def effective_render_backends(settings: Settings) -> list[str]:
    """Ordem de backends de render (F6-T05). `RENDER_BACKENDS` vence; senão o padrão do perfil."""
    explicit = [item.strip() for item in settings.render_backends.split(",") if item.strip()]
    if explicit:
        return explicit
    return list(DEFAULT_BACKENDS_BY_PROFILE.get(settings.deploy_profile, ("inline",)))
