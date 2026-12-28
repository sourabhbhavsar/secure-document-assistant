import uuid
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import Db, current_user
from app.core.embeddings import Embedder, get_embedder
from app.core.search import search
from app.db.models import User

router = APIRouter()


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class PassageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    title: str
    page: int | None
    page_end: int | None
    text: str
    similarity: float


# POST, so the question does not end up in URLs and access logs.
@router.post("/search")
def search_documents(
    body: SearchRequest,
    user: Annotated[User, Depends(current_user)],
    session: Db,
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> list[PassageOut]:
    try:
        passages = search(session, embedder, user.id, body.question)
    except Exception as error:
        structlog.get_logger().warning("search_failed", error=type(error).__name__)
        raise HTTPException(503, "Search is unavailable. Is the model server running?") from None
    return [PassageOut.model_validate(p) for p in passages]
