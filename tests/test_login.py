import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api.main import app
from app.config import Settings, get_settings
from app.core.auth import create_token
from app.db.engine import get_session
from seed.load import ALICE, BOB, load, seed_id

pytestmark = pytest.mark.db

SECRET = "t" * 40
PASSWORD = "test-password"


@pytest.fixture
def client(migrated):
    """The real API, connected as the restricted app role."""
    load(migrated["owner"], PASSWORD)
    engine = create_engine(migrated["app"])

    def session():
        with Session(engine) as s:
            yield s

    settings = Settings(_env_file=None, database_url=migrated["app"], jwt_secret=SECRET)
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def _login(client, email, password=PASSWORD):
    return client.post("/login", json={"email": email, "password": password})


def _bearer(token):
    return {"authorization": f"Bearer {token}"}


def test_login_then_me(client):
    token = _login(client, " Alice@Example.com ").json()["access_token"]
    me = client.get("/me", headers=_bearer(token)).json()
    assert me["id"] == str(ALICE)
    assert [m["role"] for m in me["memberships"]] == ["owner"]


def test_wrong_password_and_unknown_email_look_the_same(client):
    wrong = _login(client, "alice@example.com", "nope")
    unknown = _login(client, "mallory@example.com", "nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize("headers", [{}, {"authorization": "Bearer junk"}])
def test_me_needs_a_valid_token(client, headers):
    assert client.get("/me", headers=headers).status_code == 401


def test_token_for_a_user_who_no_longer_exists_is_refused(client):
    token = create_token(seed_id("deleted-user"), SECRET, 5)
    assert client.get("/me", headers=_bearer(token)).status_code == 401


def test_a_role_change_applies_to_an_existing_token(client, migrated):
    token = _login(client, "bob@example.com").json()["access_token"]
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE memberships SET role = 'viewer' WHERE user_id = :id"), {"id": BOB}
        )
    me = client.get("/me", headers=_bearer(token)).json()
    assert [m["role"] for m in me["memberships"]] == ["viewer"]
