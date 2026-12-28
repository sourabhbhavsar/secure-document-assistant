"""Rescue documents that nothing is working on.

Two ways one gets stranded: the queue was down when it was uploaded, or a worker was killed
while processing it. This runs as its own small service and looks every half minute.
"""

import time

import structlog
from redis import Redis
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.queue import RedisQueue
from app.db.models import Document
from app.logs import configure_logging
from app.worker.config import get_worker_settings

INTERVAL_SECONDS = 30


def sweep(session: Session, queue) -> list:
    """Queue every unfinished document that has no live job. Returns their ids."""
    queue.release_abandoned()
    unfinished = select(Document.id).where(Document.status.in_(["queued", "processing"]))
    stranded = [i for i in session.scalars(unfinished) if not queue.is_active(i)]
    for document_id in stranded:
        queue.enqueue(document_id)
    return stranded


def main() -> None:
    configure_logging()
    settings = get_worker_settings()
    engine = create_engine(settings.worker_database_url, pool_pre_ping=True)
    queue = RedisQueue(Redis.from_url(settings.redis_url.get_secret_value()))
    log = structlog.get_logger()
    while True:
        try:
            with Session(engine) as session:
                for document_id in sweep(session, queue):
                    log.info("requeued_stranded_document", document_id=str(document_id))
        except Exception as error:
            # The database or queue may still be starting. Try again next time.
            log.warning("sweep_failed", error=type(error).__name__)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
