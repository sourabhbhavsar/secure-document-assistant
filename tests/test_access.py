import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.main import app
from app.core.auth import hash_password
from app.db.models import Membership, User, Workspace
from seed.load import COMPANY, seed_id
from tests.conftest import PASSWORD, bearer, login

pytestmark = pytest.mark.db

SALARY = seed_id("salary-bands-2026.md")
CANARY = "CANARY-SALARY-7F3A"
# Everything else must refuse a caller who has no token. Add to this list with care.
PUBLIC = {("get", "/health"), ("get", "/ready"), ("post", "/login")}


def _headers(client, email):
    return bearer(login(client, email).json()["access_token"])


def _titles(client, headers):
    return [d["title"] for d in client.get("/documents", headers=headers).json()]


def _new_user(migrated, workspace_id=None):
    """A viewer, in the given workspace or in a new one of their own."""
    email = f"{uuid.uuid4().hex}@example.com"
    with Session(create_engine(migrated["owner"])) as session, session.begin():
        user = User(email=email, name="Temp", password_hash=hash_password(PASSWORD))
        session.add(user)
        if workspace_id is None:
            workspace = Workspace(name="Elsewhere")
            session.add(workspace)
            session.flush()
            workspace_id = workspace.id
        session.flush()
        session.add(Membership(workspace_id=workspace_id, user_id=user.id, role="viewer"))
        return email, user.id


def test_alice_sees_her_private_file_and_the_shared_ones(client):
    alice = _headers(client, "alice@example.com")
    assert _titles(client, alice) == [
        "deploy-runbook.md",
        "engineering-handbook.md",
        "salary-bands-2026.md",
    ]
    assert CANARY in client.get(f"/documents/{SALARY}", headers=alice).json()["content"]


def test_bob_sees_only_the_shared_files(client):
    bob = _headers(client, "bob@example.com")
    assert _titles(client, bob) == ["deploy-runbook.md", "engineering-handbook.md"]


def test_a_hidden_document_looks_exactly_like_a_missing_one(client):
    bob = _headers(client, "bob@example.com")
    hidden = client.get(f"/documents/{SALARY}", headers=bob)
    missing = client.get(f"/documents/{uuid.uuid4()}", headers=bob)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


def test_nothing_bob_can_fetch_contains_the_canary(client):
    bob = _headers(client, "bob@example.com")
    for document in client.get("/documents", headers=bob).json():
        assert CANARY not in client.get(f"/documents/{document['id']}", headers=bob).text


def test_another_workspace_sees_nothing(client, migrated):
    email, _ = _new_user(migrated)
    outsider = _headers(client, email)
    assert _titles(client, outsider) == []
    shared = seed_id("engineering-handbook.md")
    assert client.get(f"/documents/{shared}", headers=outsider).status_code == 404


def test_leaving_the_workspace_removes_access_at_once(client, migrated):
    email, user_id = _new_user(migrated, COMPANY)
    headers = _headers(client, email)
    assert len(_titles(client, headers)) == 2

    with Session(create_engine(migrated["owner"])) as session, session.begin():
        session.delete(session.get(Membership, (COMPANY, user_id)))

    assert _titles(client, headers) == []


def test_every_route_needs_a_token_unless_listed_as_public(client):
    """Default deny: a new route that forgets authentication fails here."""
    routes = {
        (method, path) for path, methods in app.openapi()["paths"].items() for method in methods
    }
    protected = routes - PUBLIC
    assert ("get", "/documents/{document_id}") in protected  # guard against testing nothing
    for method, path in protected:
        url = path.replace("{document_id}", str(SALARY))
        assert client.request(method, url).status_code == 401, f"{method} {path} is open"
