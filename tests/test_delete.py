import uuid

import pytest
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import Session

from app.core import access
from app.core.ingest import ingest_document
from app.db.identity import act_as
from app.db.models import Chunk, Document, Membership
from seed.load import ALICE, BOB, COMPANY, seed_id
from tests.conftest import FakeEmbedder, bearer, login

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def remove_uploads(migrated):
    yield
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(text("DELETE FROM documents WHERE storage_key IS NOT NULL"))


def _headers(client, email):
    return bearer(login(client, email).json()["access_token"])


def _upload(client, headers, **form):
    body = client.post(
        "/documents",
        headers=headers,
        files={"file": ("notes.md", b"# Notes\n\ntext")},
        data={"workspace_id": str(COMPANY), **form},
    ).json()
    return uuid.UUID(body["id"])


def _ingest(migrated, storage, document_id, embedder=None):
    with Session(create_engine(migrated["worker"])) as session:
        ingest_document(session, storage, embedder or FakeEmbedder(), document_id)


def _count(migrated, model, column, document_id):
    query = select(func.count()).select_from(model).where(column == document_id)
    with Session(create_engine(migrated["owner"])) as session:
        return session.scalar(query)


def test_delete_leaves_nothing_behind(client, migrated, storage):
    alice = _headers(client, "alice@example.com")
    document_id = _upload(client, alice)
    _ingest(migrated, storage, document_id)
    assert _count(migrated, Chunk, Chunk.document_id, document_id) == 1

    assert client.delete(f"/documents/{document_id}", headers=alice).status_code == 204

    assert _count(migrated, Document, Document.id, document_id) == 0
    assert _count(migrated, Chunk, Chunk.document_id, document_id) == 0
    assert storage.files == {}
    assert client.get(f"/documents/{document_id}", headers=alice).status_code == 404


def test_deleting_a_hidden_document_looks_like_deleting_a_missing_one(client, storage):
    document_id = _upload(client, _headers(client, "alice@example.com"))
    bob = _headers(client, "bob@example.com")
    hidden = client.delete(f"/documents/{document_id}", headers=bob)
    missing = client.delete(f"/documents/{uuid.uuid4()}", headers=bob)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert storage.files


def test_reading_a_shared_document_does_not_allow_deleting_it(client):
    bob = _headers(client, "bob@example.com")
    handbook = seed_id("engineering-handbook.md")  # Alice's, shared
    assert client.get(f"/documents/{handbook}", headers=bob).json()["can_delete"] is False
    assert client.delete(f"/documents/{handbook}", headers=bob).status_code == 403


def test_a_file_that_cannot_be_removed_is_retried_by_the_worker(client, storage, queue):
    alice = _headers(client, "alice@example.com")
    document_id = _upload(client, alice)
    storage.fail_deletes = True
    assert client.delete(f"/documents/{document_id}", headers=alice).status_code == 204
    assert queue.file_deletes == [f"documents/{document_id}"]
    assert client.get(f"/documents/{document_id}", headers=alice).status_code == 404


def test_deleting_while_the_worker_is_embedding_leaves_nothing(client, migrated, storage):
    alice = _headers(client, "alice@example.com")
    document_id = _upload(client, alice)

    class DeletedMeanwhile(FakeEmbedder):
        def embed_documents(self, texts):
            assert client.delete(f"/documents/{document_id}", headers=alice).status_code == 204
            return super().embed_documents(texts)

    _ingest(migrated, storage, document_id, DeletedMeanwhile())
    assert _count(migrated, Chunk, Chunk.document_id, document_id) == 0
    assert _count(migrated, Document, Document.id, document_id) == 0


@pytest.mark.parametrize("role", ["owner", "editor", "viewer"])
@pytest.mark.parametrize("visibility", ["workspace", "private"])
@pytest.mark.parametrize("own", [True, False])
def test_who_may_delete_in_code_and_in_the_database(client, migrated, role, visibility, own):
    """Every combination, checked against each layer on its own."""
    expected = own or (role == "owner" and visibility == "workspace")
    document_id = uuid.uuid4()
    with Session(create_engine(migrated["owner"])) as session, session.begin():
        session.get(Membership, (COMPANY, BOB)).role = role
        session.add(
            Document(
                id=document_id,
                workspace_id=COMPANY,
                owner_id=BOB if own else ALICE,
                title="t",
                content="",
                visibility=visibility,
                storage_key="documents/t",  # so it is cleaned up
            )
        )

    with Session(create_engine(migrated["owner"])) as session:
        # The owner connection ignores row-level security: only the code decides here.
        document = access.get_document(session, BOB, document_id)
        assert (document is not None and access.can_delete(session, BOB, document)) == expected

    with Session(create_engine(migrated["app"])) as session:
        act_as(session, BOB)
        result = session.execute(delete(Document).where(Document.id == document_id))
        assert result.rowcount == int(expected)
        session.rollback()
