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
from seed.load import ALICE, BOB, COMPANY
from tests.conftest import bearer, login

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


def _ingest(migrated, storage, document_id):
    with Session(create_engine(migrated["worker"])) as session:
        ingest_document(session, storage, document_id)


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
