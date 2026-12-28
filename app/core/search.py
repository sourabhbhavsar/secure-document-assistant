"""Find the passages closest in meaning to a question, among those the user may read.

The permission rule is part of the search query itself, so it filters before ranking.
Searching everything and hiding results afterwards would let hidden documents push
permitted ones out of the top results, and one missed check would leak them.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import readable_by
from app.core.embeddings import Embedder, embed
from app.db.models import Chunk, Document

TOP_K = 5


@dataclass(frozen=True)
class Passage:
    document_id: uuid.UUID
    title: str
    page: int | None
    page_end: int | None
    text: str
    similarity: float  # cosine; useful for ordering, not as a confidence


def nearest(
    session: Session, user_id: uuid.UUID, vector: list[float], model: str, limit: int = TOP_K
) -> list[Passage]:
    distance = Chunk.embedding.cosine_distance(vector)
    query = (
        select(Chunk, Document.title, distance)
        .join(Document, Document.id == Chunk.document_id)
        # Vectors from another model cannot be compared with this one.
        .where(readable_by(user_id), Chunk.embedding_model == model)
        .order_by(distance, Chunk.document_id, Chunk.position)
        .limit(limit)
    )
    return [
        Passage(c.document_id, title, c.page, c.page_end, c.text, 1 - float(d))
        for c, title, d in session.execute(query)
    ]


def search(
    session: Session, embedder: Embedder, user_id: uuid.UUID, question: str
) -> list[Passage]:
    [vector] = embed(embedder, [question])
    return nearest(session, user_id, vector, embedder.model)
