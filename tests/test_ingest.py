import io
import uuid

import pytest
from pypdf import PdfWriter
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.ingest import ingest_document
from app.db.identity import act_as
from app.db.models import Chunk
from seed.load import ALICE, BOB, COMPANY, seed_id
from tests.conftest import FakeEmbedder, bearer, login

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def remove_uploads(migrated):
    yield
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(text("DELETE FROM documents WHERE storage_key IS NOT NULL"))


def _upload(client, name="notes.md", data=b"# Notes\n\nCANARY-UPLOAD"):
    headers = bearer(login(client, "alice@example.com").json()["access_token"])
    body = client.post(
        "/documents",
        headers=headers,
        files={"file": (name, data)},
        data={"workspace_id": str(COMPANY)},
    ).json()
    return uuid.UUID(body["id"]), headers


def _ingest(migrated, storage, document_id, embedder=None):
    with Session(create_engine(migrated["worker"])) as session:
        ingest_document(session, storage, embedder or FakeEmbedder(), document_id)


def _vectors(migrated, document_id):
    query = select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.position)
    with Session(create_engine(migrated["owner"])) as session:
        return [(c.embedding_model, c.embedding) for c in session.scalars(query)]


def _chunks_seen_by(migrated, user, document_id):
    with Session(create_engine(migrated["app"])) as session:
        act_as(session, user)
        return session.scalars(select(Chunk.text).where(Chunk.document_id == document_id)).all()


def test_an_upload_is_queued_then_processed(client, migrated, storage, queue):
    document_id, headers = _upload(client)
    assert queue.jobs == [document_id]

    _ingest(migrated, storage, document_id)

    body = client.get(f"/documents/{document_id}", headers=headers).json()
    assert (body["status"], body["error"]) == ("ready", None)
    assert "CANARY-UPLOAD" in body["content"]
    assert _chunks_seen_by(migrated, ALICE, document_id) == ["# Notes\n\nCANARY-UPLOAD"]


def test_bob_sees_no_chunks_of_alices_private_file(client, migrated, storage):
    document_id, _ = _upload(client)
    _ingest(migrated, storage, document_id)
    assert _chunks_seen_by(migrated, BOB, document_id) == []


def test_running_a_job_twice_does_not_duplicate_chunks(client, migrated, storage):
    document_id, _ = _upload(client)
    _ingest(migrated, storage, document_id)
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE documents SET status = 'processing' WHERE id = :id"), {"id": document_id}
        )
    _ingest(migrated, storage, document_id)
    assert len(_chunks_seen_by(migrated, ALICE, document_id)) == 1


def test_an_unreadable_pdf_fails_with_a_reason(client, migrated, storage):
    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(100, 100)  # like a scan: a page with no text
    writer.write(pdf)
    document_id, headers = _upload(client, "scan.pdf", pdf.getvalue())

    _ingest(migrated, storage, document_id)

    body = client.get(f"/documents/{document_id}", headers=headers).json()
    assert body["status"] == "failed"
    assert "No text found" in body["error"]


def test_a_storage_outage_is_raised_so_the_job_is_retried(client, migrated, storage):
    document_id, _ = _upload(client)
    storage.files.clear()
    with pytest.raises(KeyError):
        _ingest(migrated, storage, document_id)


def test_an_upload_still_succeeds_when_the_queue_is_down(client, queue):
    queue.broken = True
    document_id, headers = _upload(client)
    assert client.get(f"/documents/{document_id}", headers=headers).json()["status"] == "queued"


def test_every_chunk_is_stored_with_its_vector_and_model(client, migrated, storage):
    document_id, _ = _upload(client)
    _ingest(migrated, storage, document_id)
    [(model, vector)] = _vectors(migrated, document_id)
    assert (model, len(vector)) == ("fake-model", 768)


class Offline(FakeEmbedder):
    def embed_documents(self, texts):
        raise ConnectionError("model server is down")


class WrongSize(FakeEmbedder):
    def embed_documents(self, texts):
        return [[1.0] * 384 for _ in texts]


@pytest.mark.parametrize(
    "embedder, error", [(Offline(), ConnectionError), (WrongSize(), ValueError)]
)
def test_a_failing_model_leaves_no_half_done_document(client, migrated, storage, embedder, error):
    document_id, headers = _upload(client)
    with pytest.raises(error):
        _ingest(migrated, storage, document_id, embedder)
    assert _vectors(migrated, document_id) == []
    assert client.get(f"/documents/{document_id}", headers=headers).json()["status"] != "ready"


def test_overlapping_chunks_do_not_repeat_text_in_the_document(client, migrated, storage):
    original = "# Long\n\n" + " ".join(f"w{n}" for n in range(1000))
    document_id, headers = _upload(client, data=original.encode())
    _ingest(migrated, storage, document_id)
    assert len(_vectors(migrated, document_id)) > 1
    assert client.get(f"/documents/{document_id}", headers=headers).json()["content"] == original


def test_a_seeded_document_is_embedded_without_changing_it(client, migrated, storage):
    document_id = seed_id("salary-bands-2026.md")
    headers = bearer(login(client, "alice@example.com").json()["access_token"])
    before = client.get(f"/documents/{document_id}", headers=headers).json()["content"]
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE documents SET status = 'queued' WHERE id = :id"), {"id": document_id}
        )
    _ingest(migrated, storage, document_id)
    after = client.get(f"/documents/{document_id}", headers=headers).json()
    assert (after["status"], after["content"]) == ("ready", before)
    assert all(model == "fake-model" for model, _ in _vectors(migrated, document_id))


@pytest.mark.parametrize(
    "role, statement",
    [
        ("worker", "SELECT * FROM users"),
        ("worker", "SELECT * FROM memberships"),
        ("worker", "UPDATE documents SET visibility = 'workspace'"),
        ("worker", "DELETE FROM documents"),
        ("app", "DELETE FROM chunks"),
        ("app", "UPDATE documents SET status = 'ready'"),
    ],
)
def test_roles_cannot_do_more_than_their_job(migrated, role, statement):
    with create_engine(migrated[role]).connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(text(statement))
