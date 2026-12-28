"""Remove a document everywhere it lives: row, chunks, vectors and stored file.

The row goes first, so the document stops appearing at once. Chunks and vectors go in the
same transaction. A job still working on it finds no row and stops.
"""

import uuid

import structlog
from sqlalchemy.orm import Session

from app.core import access
from app.core.queue import JobQueue
from app.core.storage import Storage


class NotFound(Exception):
    """Missing, or not readable. The two must look the same."""


class NotAllowed(Exception):
    """The user can read the document but may not delete it."""


def delete_document(
    session: Session,
    storage: Storage,
    queue: JobQueue,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
) -> None:
    document = access.get_document(session, user_id, document_id)
    if document is None:
        raise NotFound
    if not access.can_delete(session, user_id, document):
        raise NotAllowed
    key = document.storage_key
    session.delete(document)
    session.commit()
    if key is None:
        return
    try:
        storage.delete(key)
    except Exception as error:
        structlog.get_logger().warning("file_delete_failed", error=type(error).__name__, key=key)
        # The worker keeps trying. If the queue is down too, the key is in this log.
        try:
            queue.enqueue_file_delete(key)
        except Exception:
            structlog.get_logger().error("file_orphaned", key=key)
