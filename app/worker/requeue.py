"""Queue every upload that is not finished. Use it if a job was lost."""

from redis import Redis
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.queue import RedisQueue
from app.db.models import Document
from app.worker.config import get_worker_settings


def main() -> None:
    settings = get_worker_settings()
    queue = RedisQueue(Redis.from_url(settings.redis_url.get_secret_value()))
    unfinished = select(Document.id).where(
        Document.storage_key.is_not(None), Document.status.in_(["queued", "processing"])
    )
    with Session(create_engine(settings.worker_database_url)) as session:
        ids = session.scalars(unfinished).all()
    for document_id in ids:
        queue.enqueue(document_id)
    print(f"queued {len(ids)} documents")


if __name__ == "__main__":
    main()
