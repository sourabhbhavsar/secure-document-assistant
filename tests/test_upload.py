import uuid

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.identity import act_as
from app.db.models import Document
from seed.load import ALICE, BOB, COMPANY
from tests.conftest import bearer, login

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def remove_uploads(migrated):
    """Uploads must not leak into other tests."""
    yield
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(text("DELETE FROM documents WHERE storage_key IS NOT NULL"))


def _headers(client, email):
    return bearer(login(client, email).json()["access_token"])


def _upload(client, headers, name="notes.md", data=b"# Notes", workspace=COMPANY, **form):
    return client.post(
        "/documents",
        headers=headers,
        files={"file": (name, data)},
        data={"workspace_id": str(workspace), **form},
    )


def test_an_upload_is_stored_queued_and_private(client, storage):
    response = _upload(client, _headers(client, "alice@example.com"))
    assert response.status_code == 202
    body = response.json()
    assert (body["title"], body["status"], body["visibility"]) == ("notes.md", "queued", "private")
    assert storage.files == {f"documents/{body['id']}": b"# Notes"}


def test_bob_cannot_see_alices_private_upload(client):
    uploaded = _upload(client, _headers(client, "alice@example.com")).json()
    bob = _headers(client, "bob@example.com")
    assert uploaded["id"] not in [d["id"] for d in client.get("/documents", headers=bob).json()]
    assert client.get(f"/documents/{uploaded['id']}", headers=bob).status_code == 404


def test_a_shared_upload_is_visible_to_the_workspace(client):
    uploaded = _upload(client, _headers(client, "alice@example.com"), visibility="workspace").json()
    bob = _headers(client, "bob@example.com")
    assert client.get(f"/documents/{uploaded['id']}", headers=bob).status_code == 200


def test_the_file_name_cannot_choose_the_storage_path(client, storage):
    body = _upload(client, _headers(client, "alice@example.com"), name="../../etc/x.md").json()
    assert body["title"] == "x.md"
    assert list(storage.files) == [f"documents/{body['id']}"]


@pytest.mark.parametrize(
    "name, data, status",
    [
        ("run.exe", b"MZ", 415),
        ("fake.pdf", b"just text", 415),
        ("binary.md", b"\x00\x01", 415),
        ("latin.md", b"\xff\xfe", 415),
        ("empty.md", b"", 400),
        ("huge.md", b"a" * (10 * 1024 * 1024 + 1), 413),
    ],
)
def test_bad_files_are_refused_and_nothing_is_stored(client, storage, name, data, status):
    response = _upload(client, _headers(client, "alice@example.com"), name=name, data=data)
    assert response.status_code == status
    assert storage.files == {}


def test_a_pdf_is_accepted(client):
    alice = _headers(client, "alice@example.com")
    assert _upload(client, alice, name="a.pdf", data=b"%PDF-1.7\n").status_code == 202


def test_uploading_to_someone_elses_workspace_is_refused(client, storage):
    alice = _headers(client, "alice@example.com")
    assert _upload(client, alice, workspace=uuid.uuid4()).status_code == 403
    assert storage.files == {}


def test_a_viewer_may_not_upload(client, migrated, storage):
    # load() in the client fixture resets Bob to editor for the next test.
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE memberships SET role = 'viewer' WHERE user_id = :id"), {"id": BOB}
        )
    assert _upload(client, _headers(client, "bob@example.com")).status_code == 403
    assert storage.files == {}


@pytest.mark.parametrize("owner, workspace", [(ALICE, COMPANY), (BOB, None)])
def test_database_refuses_an_insert_the_core_rule_should_have(client, migrated, owner, workspace):
    """Row-level security alone: Bob cannot add as Alice, or to another workspace."""
    if workspace is None:
        workspace = uuid.uuid4()
    with Session(create_engine(migrated["app"])) as session:
        act_as(session, BOB)
        session.add(
            Document(
                workspace_id=workspace,
                owner_id=owner,
                title="t",
                content="",
                visibility="workspace",
            )
        )
        with pytest.raises(ProgrammingError, match="row-level security"):
            session.commit()
    with Session(create_engine(migrated["owner"])) as session:
        assert session.scalars(select(Document).where(Document.title == "t")).all() == []
