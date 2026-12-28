"""Who may read, add or delete a document. Only this file in the application decides it.

A user may read a document when both are true:
  1. they are a member of the document's workspace, and
  2. the document is visible to the workspace, or they own it.

The rule is a SQL condition, so the database filters before returning anything. The same
condition can later sit inside the search query, filtering before ranking.

Every function takes the id of the authenticated user. It must come from the token,
never from anything the caller or a model sends.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, Membership


def readable_by(user_id: uuid.UUID) -> ColumnElement[bool]:
    """A WHERE condition that keeps only the documents this user may read."""
    is_member = exists().where(
        Membership.workspace_id == Document.workspace_id,
        Membership.user_id == user_id,
    )
    visible = or_(Document.visibility == "workspace", Document.owner_id == user_id)
    return and_(is_member, visible)


def can_upload(session: Session, user_id: uuid.UUID, workspace_id: uuid.UUID) -> bool:
    """Owners and editors may add documents. Viewers and outsiders may not."""
    membership = session.get(Membership, (workspace_id, user_id))
    return membership is not None and membership.role in ("owner", "editor")


def can_delete(session: Session, user_id: uuid.UUID, document: Document) -> bool:
    """Your own documents, and shared ones if you own the workspace."""
    membership = session.get(Membership, (document.workspace_id, user_id))
    if membership is None:
        return False
    if document.owner_id == user_id:
        return True
    return membership.role == "owner" and document.visibility == "workspace"


def list_documents(session: Session, user_id: uuid.UUID) -> Sequence[Document]:
    query = select(Document).where(readable_by(user_id)).order_by(Document.title, Document.id)
    return session.scalars(query).all()


def get_document(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
    """None both when the document does not exist and when the user may not read it."""
    query = select(Document).where(Document.id == document_id, readable_by(user_id))
    return session.scalars(query).one_or_none()


def warnings_for(session: Session, user_id: uuid.UUID, document: Document) -> list[str]:
    """What was flagged in a document. Only its owner is told."""
    if document.owner_id != user_id:
        return []
    flags = session.scalars(select(Chunk.flags).where(Chunk.document_id == document.id))
    return sorted({flag for chunk in flags for flag in chunk})
