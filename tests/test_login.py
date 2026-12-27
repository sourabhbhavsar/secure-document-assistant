import pytest
from sqlalchemy import create_engine, text

from app.core.auth import create_token
from seed.load import ALICE, BOB, seed_id
from tests.conftest import SECRET, bearer, login

pytestmark = pytest.mark.db


def test_login_then_me(client):
    token = login(client, " Alice@Example.com ").json()["access_token"]
    me = client.get("/me", headers=bearer(token)).json()
    assert me["id"] == str(ALICE)
    assert [m["role"] for m in me["memberships"]] == ["owner"]


def test_wrong_password_and_unknown_email_look_the_same(client):
    wrong = login(client, "alice@example.com", "nope")
    unknown = login(client, "mallory@example.com", "nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize("headers", [{}, {"authorization": "Bearer junk"}])
def test_me_needs_a_valid_token(client, headers):
    assert client.get("/me", headers=headers).status_code == 401


def test_token_for_a_user_who_no_longer_exists_is_refused(client):
    token = create_token(seed_id("deleted-user"), SECRET, 5)
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_a_role_change_applies_to_an_existing_token(client, migrated):
    token = login(client, "bob@example.com").json()["access_token"]
    with create_engine(migrated["owner"]).begin() as connection:
        connection.execute(
            text("UPDATE memberships SET role = 'viewer' WHERE user_id = :id"), {"id": BOB}
        )
    me = client.get("/me", headers=bearer(token)).json()
    assert [m["role"] for m in me["memberships"]] == ["viewer"]
