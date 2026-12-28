"""The wiring between the API's queue and the worker, with an in-memory Redis."""

import uuid

import pytest
from fakeredis import FakeRedis
from rq import SimpleWorker
from rq.serializers import JSONSerializer

from app.core.queue import QUEUE_NAME, RedisQueue
from app.worker import jobs


@pytest.fixture
def seen(monkeypatch):
    calls = []
    monkeypatch.setenv("WORKER_DATABASE_URL", "postgresql+psycopg://x@127.0.0.1:1/x")
    monkeypatch.setenv("REDIS_URL", "redis://unused")
    monkeypatch.setenv("S3_ACCESS_KEY", "a")
    monkeypatch.setenv("S3_SECRET_KEY", "b")
    monkeypatch.setattr(
        jobs, "ingest_document", lambda session, storage, embedder, i: calls.append(i)
    )
    return calls


def test_a_queued_id_reaches_the_ingest_code(seen):
    connection, document_id = FakeRedis(), uuid.uuid4()
    RedisQueue(connection).enqueue(document_id)
    worker = SimpleWorker([QUEUE_NAME], connection=connection, serializer=JSONSerializer)
    worker.work(burst=True)
    assert seen == [document_id]


def test_the_queue_knows_which_documents_have_a_live_job(seen):
    connection, document_id = FakeRedis(), uuid.uuid4()
    queue = RedisQueue(connection)
    assert not queue.is_active(document_id)
    queue.enqueue(document_id)
    assert queue.is_active(document_id)
    SimpleWorker([QUEUE_NAME], connection=connection, serializer=JSONSerializer).work(burst=True)
    assert not queue.is_active(document_id)
    queue.release_abandoned()  # nothing to release, and no error
