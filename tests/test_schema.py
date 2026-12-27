import uuid

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.models import Document, Membership, User, Workspace
from seed.load import ALICE, load, seed_id
from tests.conftest import alembic_config

pytestmark = pytest.mark.db


@pytest.fixture
def session(migrated):
    """An owner session whose changes are thrown away after the test."""
    with Session(create_engine(migrated["owner"])) as session:
        yield session
        session.rollback()


def test_migrations_reverse_cleanly_and_match_the_models(migrated):
    config = alembic_config(migrated["owner"])
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)  # fails if the models and the migrations have drifted apart


def _member(session, role="viewer"):
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="Test")
    workspace = Workspace(name="Test")
    session.add_all([user, workspace])
    session.flush()
    session.add(Membership(workspace_id=workspace.id, user_id=user.id, role=role))
    session.flush()
    return user, workspace


def _document(workspace, owner_id, visibility="private"):
    return Document(
        workspace_id=workspace.id,
        owner_id=owner_id,
        title="t",
        content="c",
        visibility=visibility,
    )


def _rejected(session, row, constraint):
    session.add(row)
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()


def test_email_is_unique(session):
    user, _ = _member(session)
    _rejected(session, User(email=user.email, name="Other"), "uq_users_email")


def test_email_must_be_lowercase(session):
    _rejected(session, User(email="A@example.com", name="A"), "ck_users_email_lowercase")


def test_unknown_role_is_rejected(session):
    with pytest.raises(IntegrityError, match="ck_memberships_role"):
        _member(session, role="admin")


def test_unknown_visibility_is_rejected(session):
    user, workspace = _member(session)
    _rejected(session, _document(workspace, user.id, "public"), "ck_documents_visibility")


def test_document_owner_must_be_a_member_of_the_workspace(session):
    _, workspace = _member(session)
    outsider, _ = _member(session)
    _rejected(session, _document(workspace, outsider.id), "fk_documents_workspace_id_memberships")


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE sneaky (id int)",
        "DELETE FROM documents",
        "UPDATE memberships SET role = 'owner'",
        "INSERT INTO workspaces (name) VALUES ('x')",
    ],
)
def test_app_role_cannot_write_or_change_the_schema(migrated, statement):
    with create_engine(migrated["app"]).connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(text(statement))


def test_seed_loads_twice_without_duplicates(migrated):
    load(migrated["owner"], "test-password")
    load(migrated["owner"], "test-password")
    with Session(create_engine(migrated["owner"])) as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 3
        salary = session.get(Document, seed_id("salary-bands-2026.md"))
        assert (salary.owner_id, salary.visibility) == (ALICE, "private")
