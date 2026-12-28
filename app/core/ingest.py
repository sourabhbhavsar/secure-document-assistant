"""Turn a queued document into searchable chunks, each with a vector.

Safe to run more than once for the same document: queues can deliver a job twice.
"""

import hashlib
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.chunking import chunk_markdown
from app.core.embeddings import Embedder, embed
from app.core.extract import Unreadable, extract
from app.core.injection import find_instructions
from app.core.storage import Storage
from app.db.models import Chunk, Document

# Above what normal retries use, so it only stops a file that keeps killing the worker.
MAX_ATTEMPTS = 5


def _locked(session: Session, document_id: uuid.UUID) -> Document | None:
    query = select(Document).where(Document.id == document_id).with_for_update()
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()


def replace_chunks(
    session: Session, document: Document, pieces, vectors=None, model: str | None = None
) -> None:
    """Old chunks go and new ones arrive in the caller's transaction, all or nothing."""
    session.execute(delete(Chunk).where(Chunk.document_id == document.id))
    session.add_all(
        Chunk(
            document_id=document.id,
            position=position,
            page=piece.page,
            page_end=piece.page_end,
            text=piece.text,
            content_hash=hashlib.sha256(piece.text.encode()).hexdigest(),
            embedding=vectors[position] if vectors else None,
            embedding_model=model,
            flags=find_instructions(piece.text),
        )
        for position, piece in enumerate(pieces)
    )


def ingest_document(
    session: Session, storage: Storage, embedder: Embedder, document_id: uuid.UUID
) -> None:
    document = _locked(session, document_id)
    if document is None or document.status == "ready":
        return
    if document.attempts >= MAX_ATTEMPTS:
        mark_failed(session, document_id, "Processing failed repeatedly")
        return
    document.status, document.error = "processing", None
    document.attempts += 1
    session.commit()  # so the user can see it

    try:
        if document.storage_key:
            content, pieces = extract(document.title, storage.get(document.storage_key))
        else:  # seeded documents have their text but no file
            content, pieces = document.content, chunk_markdown(document.content)
    except Unreadable as reason:
        mark_failed(session, document_id, str(reason))
        return
    # Slow, so done while no row is locked.
    vectors = embed(embedder, [piece.text for piece in pieces])

    document = _locked(session, document_id)
    if document is None:
        return
    replace_chunks(session, document, pieces, vectors, embedder.model)
    document.content = content
    document.status, document.error, document.attempts = "ready", None, 0
    session.commit()


def mark_failed(session: Session, document_id: uuid.UUID, reason: str) -> None:
    session.rollback()
    if document := _locked(session, document_id):
        document.status, document.error = "failed", reason
        session.commit()
