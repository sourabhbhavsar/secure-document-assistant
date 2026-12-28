"""The worker's own settings. It has no use for the token secret, so it never receives it."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    worker_database_url: str
    redis_url: SecretStr
    s3_endpoint: str = "http://localhost:8333"
    s3_bucket: str = "documents"
    s3_access_key: SecretStr
    s3_secret_key: SecretStr
    embedding_url: str = "http://localhost:11434/v1"
    embedding_model: str = "nomic-embed-text"
    # Ollama ignores it, but the client insists on a value.
    embedding_api_key: SecretStr = SecretStr("ollama")


@lru_cache
def get_worker_settings() -> WorkerSettings:
    return WorkerSettings()
