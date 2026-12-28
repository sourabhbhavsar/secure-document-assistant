"""The jobs RQ runs. Thin: the work itself is in app/core."""

import uuid

import structlog
from rq import get_current_job
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.embeddings import openai_compatible_embedder
from app.core.ingest import ingest_document, mark_failed
from app.core.storage import get_storage
from app.worker.config import get_worker_settings


def ingest(document_id: str) -> None:
    settings = get_worker_settings()
    log = structlog.get_logger().bind(document_id=document_id)
    with Session(create_engine(settings.worker_database_url)) as session:
        try:
            embedder = openai_compatible_embedder(
                settings.embedding_url,
                settings.embedding_model,
                settings.embedding_api_key.get_secret_value(),
            )
            ingest_document(session, get_storage(settings), embedder, uuid.UUID(document_id))
            log.info("ingest_finished")
        except Exception as error:
            # Type only: a message or traceback can quote the document.
            log.warning("ingest_error", error=type(error).__name__)
            job = get_current_job()
            if job is None or not job.retries_left:
                mark_failed(session, uuid.UUID(document_id), "Processing failed. Try again later")
            raise RuntimeError(f"ingest failed: {type(error).__name__}") from None


def delete_file(key: str) -> None:
    """Finish a deletion when the file store was unreachable at the time."""
    get_storage(get_worker_settings()).delete(key)
    structlog.get_logger().info("file_deleted", key=key)
