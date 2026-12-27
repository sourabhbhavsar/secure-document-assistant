"""Accept a new file. Every upload is untrusted input."""

import hashlib
import uuid
from pathlib import PurePosixPath

import structlog
from sqlalchemy.orm import Session

from app.core import access
from app.core.queue import JobQueue
from app.core.storage import Storage
from app.db.models import Document


class UploadRejected(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


def _title(filename: str) -> str:
    """The file's name without any path or control characters. Only ever shown, never a path."""
    name = PurePosixPath(filename.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable()).strip()[-200:]


def _check_content(title: str, data: bytes) -> None:
    """The name says what the file claims to be. Look at the bytes to see whether it is."""
    suffix = PurePosixPath(title).suffix.lower()
    if suffix not in (".md", ".pdf"):
        raise UploadRejected(415, "Only .md and .pdf files are accepted")
    if not data:
        raise UploadRejected(400, "The file is empty")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise UploadRejected(415, "The file is not a PDF")
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise UploadRejected(415, "The file is not UTF-8 text") from None
    if "\x00" in text or text.startswith("%PDF-"):
        raise UploadRejected(415, "The file is not a text file")


def upload_document(
    session: Session,
    storage: Storage,
    queue: JobQueue,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
    filename: str,
    data: bytes,
    visibility: str,
    max_bytes: int,
) -> Document:
    # Permission first, so a refused upload stores nothing.
    if not access.can_upload(session, user_id, workspace_id):
        raise UploadRejected(403, "You may not upload to this workspace")
    if len(data) > max_bytes:
        raise UploadRejected(413, f"The file is larger than {max_bytes // (1024 * 1024)} MB")
    title = _title(filename)
    _check_content(title, data)

    document_id = uuid.uuid4()
    document = Document(
        id=document_id,
        workspace_id=workspace_id,
        owner_id=user_id,
        title=title,
        content="",  # the worker fills this in
        visibility=visibility,
        status="queued",
        storage_key=f"documents/{document_id}",  # never built from the file name
        content_hash=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )
    # File first: a row must never point at a file that is not there.
    storage.put(document.storage_key, data)
    try:
        session.add(document)
        session.commit()
    except Exception:
        storage.delete(f"documents/{document_id}")
        raise
    # After the commit, so the worker cannot look for a row that is not there yet.
    try:
        queue.enqueue(document_id)
    except Exception as error:
        # The upload is safe. 'make requeue' picks it up once the queue is back.
        structlog.get_logger().warning("enqueue_failed", error=type(error).__name__)
    return document
