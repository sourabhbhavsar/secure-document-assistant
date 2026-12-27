import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.auth import Db, current_user
from app.core import access
from app.db.models import User

router = APIRouter(prefix="/documents")
CurrentUser = Annotated[User, Depends(current_user)]


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    visibility: str


class DocumentOut(DocumentSummary):
    content: str


@router.get("")
def list_documents(user: CurrentUser, session: Db) -> list[DocumentSummary]:
    return [DocumentSummary.model_validate(d) for d in access.list_documents(session, user.id)]


@router.get("/{document_id}")
def get_document(document_id: uuid.UUID, user: CurrentUser, session: Db) -> DocumentOut:
    document = access.get_document(session, user.id, document_id)
    if document is None:
        # Not 403: that would confirm that a hidden document exists.
        raise HTTPException(404, "Document not found")
    return DocumentOut.model_validate(document)
