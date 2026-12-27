import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict

from app.api.auth import Config, Db, current_user
from app.core import access
from app.core.queue import JobQueue, get_queue
from app.core.storage import Storage, get_storage
from app.core.uploads import UploadRejected, upload_document
from app.db.models import User

router = APIRouter(prefix="/documents")
CurrentUser = Annotated[User, Depends(current_user)]


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    visibility: str
    status: str
    error: str | None


class DocumentOut(DocumentSummary):
    content: str


@router.get("")
def list_documents(user: CurrentUser, session: Db) -> list[DocumentSummary]:
    return [DocumentSummary.model_validate(d) for d in access.list_documents(session, user.id)]


@router.post("", status_code=202)
def upload(
    file: UploadFile,
    workspace_id: Annotated[uuid.UUID, Form()],
    user: CurrentUser,
    session: Db,
    settings: Config,
    storage: Annotated[Storage, Depends(get_storage)],
    queue: Annotated[JobQueue, Depends(get_queue)],
    visibility: Annotated[Literal["workspace", "private"], Form()] = "private",
) -> DocumentSummary:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        document = upload_document(
            session,
            storage,
            queue,
            user.id,
            workspace_id,
            file.filename or "",
            file.file.read(max_bytes + 1),  # one extra byte shows it is too big
            visibility,
            max_bytes,
        )
    except UploadRejected as rejected:
        raise HTTPException(rejected.status, rejected.reason) from None
    return DocumentSummary.model_validate(document)


@router.get("/{document_id}")
def get_document(document_id: uuid.UUID, user: CurrentUser, session: Db) -> DocumentOut:
    document = access.get_document(session, user.id, document_id)
    if document is None:
        # Not 403: that would confirm that a hidden document exists.
        raise HTTPException(404, "Document not found")
    return DocumentOut.model_validate(document)
