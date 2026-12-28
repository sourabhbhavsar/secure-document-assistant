"""Turn text into vectors, through any server that speaks the OpenAI embeddings API.

Ollama does locally; a hosted provider is a change of settings. Vectors from different
models cannot be compared, so the model's name is stored with every vector.
"""

from functools import lru_cache
from typing import Annotated, Protocol

from fastapi import Depends
from langchain_openai import OpenAIEmbeddings

from app.config import Settings, get_settings

DIMENSIONS = 768  # the size of the database column


class Embedder(Protocol):
    model: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...


@lru_cache
def openai_compatible_embedder(url: str, model: str, api_key: str) -> Embedder:
    """One client per process for each configuration, so its connections are reused."""
    return OpenAIEmbeddings(
        base_url=url,
        model=model,
        api_key=api_key,
        # Send plain text. The default sends OpenAI token numbers, which other servers reject.
        check_embedding_ctx_length=False,
        chunk_size=32,  # texts per request
        timeout=60,
        max_retries=2,
    )


def get_embedder(settings: Annotated[Settings, Depends(get_settings)]) -> Embedder:
    """For the API and the worker, whose settings have the same embedding fields."""
    return openai_compatible_embedder(
        settings.embedding_url,
        settings.embedding_model,
        settings.embedding_api_key.get_secret_value(),
    )


def embed(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    """Fails loudly rather than store vectors that are missing or the wrong size."""
    vectors = embedder.embed_documents(texts)
    if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
        raise ValueError(f"expected {len(texts)} vectors of {DIMENSIONS} numbers")
    return vectors
