from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./data/autochannel.db"
    app_master_key: str = ""
    deploy_profile: str = "dev"  # dev | desktop | hybrid


@lru_cache
def get_settings() -> Settings:
    return Settings()
