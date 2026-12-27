"""Process every upload again. Use it after changing how documents are split."""

from redis import Redis
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.core.queue import RedisQueue
from app.db.models import Document
from app.worker.config import get_worker_settings


def main() -> None:
    settings = get_worker_settings()
    queue = RedisQueue(Redis.from_url(settings.redis_url.get_secret_value()))
    uploads = Document.storage_key.is_not(None)
    with Session(create_engine(settings.worker_database_url)) as session:
        ids = session.scalars(select(Document.id).where(uploads)).all()
        # Old chunks stay until the new ones replace them.
        session.execute(update(Document).where(uploads).values(status="queued"))
        session.commit()
    for document_id in ids:
        queue.enqueue(document_id)
    print(f"queued {len(ids)} documents")


if __name__ == "__main__":
    main()
