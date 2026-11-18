from functools import lru_cache

from pydantic import Field, SecretStr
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
    # Base do redirect OAuth (loopback). Tem de bater com o cadastrado no cliente do Google.
    oauth_base_url: str = Field(default="http://127.0.0.1:8000", validation_alias="OAUTH_BASE_URL")


@lru_cache
def get_settings() -> Settings:
    return Settings()
