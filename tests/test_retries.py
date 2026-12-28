import threading
import uuid

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.core.ingest import MAX_ATTEMPTS, ingest_document
from app.db.models import Chunk, Document
from app.worker.sweep import sweep
from seed.load import COMPANY
from tests.conftest import FakeEmbedder, MemoryQueue, bearer, login

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def remove_uploads(migrated):
    yield
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(text("DELETE FROM documents WHERE storage_key IS NOT NULL"))


def _upload(client, email="alice@example.com", data=b"# Notes\n\ntext", **form):
    headers = bearer(login(client, email).json()["access_token"])
    return client.post(
        "/documents",
        headers=headers,
        files={"file": ("notes.md", data)},
        data={"workspace_id": str(COMPANY), **form},
    )


def _ingest(migrated, storage, document_id, embedder=None):
    with Session(create_engine(migrated["worker"])) as session:
        ingest_document(session, storage, embedder or FakeEmbedder(), uuid.UUID(document_id))


def _row(migrated, document_id):
    with Session(create_engine(migrated["owner"])) as session:
        document = session.get(Document, uuid.UUID(document_id))
        return document.status, document.attempts


def _set_status(migrated, document_id, status):
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE documents SET status = :s WHERE id = :i"),
            {"s": status, "i": document_id},
        )


def test_the_same_file_twice_gives_the_same_document(client, storage, queue):
    first, second = _upload(client), _upload(client)
    assert (first.status_code, second.status_code) == (202, 200)
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["duplicate"] is True
    assert len(storage.files) == len(queue.jobs) == 1


def test_another_users_copy_is_not_revealed(client, storage):
    """Telling Bob his upload is a duplicate would tell him Alice has that file."""
    alice, bob = _upload(client), _upload(client, "bob@example.com")
    assert bob.status_code == 202
    assert bob.json()["duplicate"] is False
    assert bob.json()["id"] != alice.json()["id"]


def test_a_failed_upload_can_be_tried_again(client, migrated, storage):
    first = _upload(client).json()["id"]
    _set_status(migrated, first, "failed")
    second = _upload(client)
    assert second.status_code == 202
    assert second.json()["id"] != first
    assert list(storage.files) == [f"documents/{second.json()['id']}"]


def test_two_workers_on_one_document_leave_one_set_of_chunks(client, migrated, storage):
    document_id = _upload(client).json()["id"]
    both_started = threading.Barrier(2, timeout=10)

    class Together(FakeEmbedder):
        def embed_documents(self, texts):
            both_started.wait()
            return super().embed_documents(texts)

    failures = []

    def run():
        try:
            _ingest(migrated, storage, document_id, Together())
        except Exception as error:
            failures.append(error)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures == []
    query = select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)
    with Session(create_engine(migrated["owner"])) as session:
        assert session.scalar(query) == 1


def test_a_document_that_keeps_killing_the_worker_is_given_up_on(client, migrated, storage):
    document_id = _upload(client).json()["id"]

    class Dies(FakeEmbedder):
        def embed_documents(self, texts):
            raise SystemExit  # not an Exception: like the process disappearing

    for attempt in range(1, MAX_ATTEMPTS + 1):
        with pytest.raises(SystemExit):
            _ingest(migrated, storage, document_id, Dies())
        assert _row(migrated, document_id) == ("processing", attempt)

    _ingest(migrated, storage, document_id, Dies())  # does not try again
    assert _row(migrated, document_id)[0] == "failed"


def test_success_resets_the_attempt_count(client, migrated, storage):
    document_id = _upload(client).json()["id"]
    _ingest(migrated, storage, document_id)
    assert _row(migrated, document_id) == ("ready", 0)


def test_sweep_queues_only_documents_nothing_is_working_on(client, migrated):
    stranded = _upload(client).json()["id"]
    busy = _upload(client, data=b"# Other\n\ntext").json()["id"]
    done = _upload(client, data=b"# Done\n\ntext").json()["id"]
    _set_status(migrated, stranded, "processing")
    _set_status(migrated, done, "ready")
    queue = MemoryQueue()
    queue.active = {uuid.UUID(busy)}

    with Session(create_engine(migrated["worker"])) as session:
        assert sweep(session, queue) == queue.jobs == [uuid.UUID(stranded)]
