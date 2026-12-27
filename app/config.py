"""Settings come from environment variables (or a local .env file), never from code."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    # No default: the API should fail loudly at startup rather than guess a database.
    database_url: str
    # Owner role, used only by migrations and seeding. The API does not need it.
    migration_database_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
