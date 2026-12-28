"""Hand work to the background worker. A job carries only an id or a file key, never content."""

import uuid
from typing import Annotated, Protocol

from fastapi import Depends
from redis import Redis
from rq import Queue, Retry
from rq.serializers import JSONSerializer

from app.config import Settings, get_settings

QUEUE_NAME = "ingest"


class JobQueue(Protocol):
    def enqueue(self, document_id: uuid.UUID) -> None: ...

    def enqueue_file_delete(self, key: str) -> None: ...


class RedisQueue:
    def __init__(self, connection: Redis):
        # JSON, not the default pickle: reading a pickled job can run arbitrary code.
        self.queue = Queue(QUEUE_NAME, connection=connection, serializer=JSONSerializer)

    def enqueue(self, document_id: uuid.UUID) -> None:
        self.queue.enqueue(
            "app.worker.jobs.ingest",
            str(document_id),
            retry=Retry(max=3, interval=[10, 30, 60]),
            job_timeout=900,  # a long PDF takes a while to embed locally
        )

    def enqueue_file_delete(self, key: str) -> None:
        self.queue.enqueue(
            "app.worker.jobs.delete_file",
            key,
            retry=Retry(max=5, interval=[10, 60, 300, 900, 3600]),
        )


def get_queue(settings: Annotated[Settings, Depends(get_settings)]) -> JobQueue:
    if not settings.redis_url:
        raise RuntimeError("REDIS_URL must be set")
    url = settings.redis_url.get_secret_value()
    return RedisQueue(Redis.from_url(url, socket_connect_timeout=2, socket_timeout=5))
