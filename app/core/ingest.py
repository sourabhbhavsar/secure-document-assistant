"""Turn a queued upload into searchable chunks.

Safe to run more than once for the same document: queues can deliver a job twice.
"""

import hashlib
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.extract import Unreadable, extract
from app.core.storage import Storage
from app.db.models import Chunk, Document


def _locked(session: Session, document_id: uuid.UUID) -> Document | None:
    query = select(Document).where(Document.id == document_id).with_for_update()
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()


def replace_chunks(session: Session, document: Document, pieces) -> None:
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
        )
        for position, piece in enumerate(pieces)
    )


def ingest_document(session: Session, storage: Storage, document_id: uuid.UUID) -> None:
    document = _locked(session, document_id)
    if document is None or document.storage_key is None or document.status == "ready":
        return
    document.status, document.error = "processing", None
    session.commit()  # so the user can see it

    try:
        pieces = extract(document.title, storage.get(document.storage_key))
    except Unreadable as reason:
        mark_failed(session, document_id, str(reason))
        return

    document = _locked(session, document_id)
    if document is None:
        return
    replace_chunks(session, document, pieces)
    document.content = "\n\n".join(piece.text for piece in pieces)
    document.status, document.error = "ready", None
    session.commit()


def mark_failed(session: Session, document_id: uuid.UUID, reason: str) -> None:
    session.rollback()
    if document := _locked(session, document_id):
        document.status, document.error = "failed", reason
        session.commit()
