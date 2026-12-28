"""Settings come from environment variables (or a local .env file), never from code."""

from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    # No default: the API should fail loudly at startup rather than guess a database.
    database_url: str
    # Owner role, used only by migrations and seeding. The API does not need it.
    migration_database_url: str | None = None
    # Signs login tokens. Anyone who knows it can log in as anyone.
    jwt_secret: SecretStr
    access_token_minutes: int = 15
    # Password given to the synthetic users by 'make seed'. Local development only.
    seed_password: SecretStr | None = None

    # Original files. Any S3-compatible store works.
    s3_endpoint: str = "http://localhost:8333"
    s3_bucket: str = "documents"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    max_upload_mb: int = 10
    # Job queue. Holds the password, hence secret.
    redis_url: SecretStr | None = None

    # Embeds the question for search. Must be the same model the worker used.
    embedding_url: str = "http://localhost:11434/v1"
    embedding_model: str = "nomic-embed-text"
    embedding_api_key: SecretStr = SecretStr("ollama")

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 32 or secret.startswith("change-me"):
            raise ValueError("JWT_SECRET must be a random value of at least 32 characters")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
