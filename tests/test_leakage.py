"""No user ever sees a document they may not, in worlds nobody thought to write by hand.

Hypothesis builds random users, workspaces, roles and documents. A plain-Python model says
who may see what, and every layer must agree with it exactly: the rule in the core service,
row-level security on its own, and the API.
"""

import uuid
from dataclasses import dataclass

import pytest
from alembic import command
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.api.main import app
from app.config import Settings, get_settings
from app.core import access
from app.core.auth import create_token
from app.core.embeddings import get_embedder
from app.core.search import nearest
from app.db.engine import get_session
from app.db.identity import act_as
from app.db.models import ROLES, VISIBILITIES, Chunk, Document, Membership, User, Workspace
from tests.conftest import SECRET, FakeEmbedder, alembic_config, bearer

# Every chunk and every question get the same vector, so only permissions decide.
VECTOR = [1.0] * 768


class SameVector(FakeEmbedder):
    def embed_documents(self, texts):
        return [VECTOR for _ in texts]


pytestmark = pytest.mark.db


@dataclass(frozen=True)
class World:
    """Users and workspaces are just numbers here; they get real ids when saved."""

    users: int
    workspaces: int
    memberships: dict  # (user, workspace) -> role
    documents: list  # (owner, workspace, visibility)

    def may_read(self, user: int, document: int) -> bool:
        """The rule, written a third time, independently of the code under test."""
        owner, workspace, visibility = self.documents[document]
        member = (user, workspace) in self.memberships
        return member and (visibility == "workspace" or owner == user)


@st.composite
def worlds(draw):
    users = draw(st.integers(1, 4))
    workspaces = draw(st.integers(1, 3))
    pairs = st.tuples(st.integers(0, users - 1), st.integers(0, workspaces - 1))
    memberships = draw(st.dictionaries(pairs, st.sampled_from(ROLES), min_size=1))
    document = st.tuples(st.sampled_from(sorted(memberships)), st.sampled_from(VISIBILITIES))
    documents = [
        (owner, workspace, visibility)
        for (owner, workspace), visibility in draw(st.lists(document, min_size=1, max_size=6))
    ]
    return World(users, workspaces, memberships, documents)


def _empty(engine):
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, workspaces CASCADE"))


def _save(engine, world: World):
    """Replace the database contents with this world. Returns the ids of users and documents."""
    _empty(engine)
    users = [uuid.uuid4() for _ in range(world.users)]
    workspaces = [uuid.uuid4() for _ in range(world.workspaces)]
    documents = [uuid.uuid4() for _ in world.documents]
    with Session(engine) as session, session.begin():
        session.add_all(User(id=i, email=f"{i.hex}@example.com", name="u") for i in users)
        session.add_all(Workspace(id=i, name="w") for i in workspaces)
        session.flush()
        session.add_all(
            Membership(user_id=users[u], workspace_id=workspaces[w], role=role)
            for (u, w), role in world.memberships.items()
        )
        session.flush()
        session.add_all(
            Document(
                id=documents[i],
                owner_id=users[owner],
                workspace_id=workspaces[workspace],
                visibility=visibility,
                title="t",
                content="c",
            )
            for i, (owner, workspace, visibility) in enumerate(world.documents)
        )
        session.flush()
        session.add_all(
            Chunk(
                document_id=document_id,
                position=0,
                text="c",
                content_hash="h",
                embedding=VECTOR,
                embedding_model=SameVector.model,
            )
            for document_id in documents
        )
    return users, documents


@dataclass
class Stack:
    owner: object  # bypasses row-level security
    app: object  # subject to it
    api: TestClient


@pytest.fixture(scope="module")
def stack(migrated):
    owner, restricted = create_engine(migrated["owner"]), create_engine(migrated["app"])

    def session():
        with Session(restricted) as s:
            yield s

    config = Settings(_env_file=None, database_url=migrated["app"], jwt_secret=SECRET)
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_settings] = lambda: config
    app.dependency_overrides[get_embedder] = SameVector
    yield Stack(owner, restricted, TestClient(app))
    app.dependency_overrides.clear()
    _empty(owner)  # leave nothing behind for other tests


def assert_no_layer_disagrees(stack: Stack, world: World):
    users, documents = _save(stack.owner, world)
    for user, user_id in enumerate(users):
        allowed = {documents[d] for d in range(len(documents)) if world.may_read(user, d)}

        # 1. The core rule alone: the owner connection ignores row-level security.
        with Session(stack.owner) as session:
            listed = {d.id for d in access.list_documents(session, user_id)}
            fetched = {i for i in documents if access.get_document(session, user_id, i)}
        assert listed == fetched == allowed, f"core rule, user {user}"
        with Session(stack.owner) as session:
            found = nearest(session, user_id, VECTOR, SameVector.model, limit=100)
        assert {p.document_id for p in found} == allowed, f"search rule, user {user}"

        # 2. Row-level security alone: a query with no WHERE clause.
        with Session(stack.app) as session:
            act_as(session, user_id)
            assert set(session.scalars(select(Document.id))) == allowed, f"database, user {user}"
            chunks = set(session.scalars(select(Chunk.document_id)))
            assert chunks == allowed, f"database chunks, user {user}"

        # 3. The API, as a caller would use it.
        headers = bearer(create_token(user_id, SECRET, 5))
        results = stack.api.post("/search", headers=headers, json={"question": "q"}).json()
        # At most five come back, all permitted, and all of them when there are few.
        ids = {uuid.UUID(r["document_id"]) for r in results}
        assert ids <= allowed and len(results) == min(5, len(allowed)), f"API search, user {user}"
        listing = stack.api.get("/documents", headers=headers).json()
        assert {uuid.UUID(d["id"]) for d in listing} == allowed, f"API list, user {user}"
        for document_id in documents:
            status = stack.api.get(f"/documents/{document_id}", headers=headers).status_code
            assert status == (200 if document_id in allowed else 404), f"API get, user {user}"


@settings(max_examples=50, deadline=None)
@given(worlds())
def test_no_user_ever_sees_a_document_they_may_not(stack, world):
    assert_no_layer_disagrees(stack, world)


def test_the_check_notices_a_leaking_policy(stack, migrated):
    """A test that has never failed proves little, so break a policy and expect a failure."""
    # User 1 shares a workspace with user 0, whose document is private.
    world = World(2, 1, {(0, 0): "owner", (1, 0): "viewer"}, [(0, 0, "private")])
    try:
        with stack.owner.begin() as connection:
            connection.execute(text("ALTER POLICY readable_documents ON documents USING (true)"))
        with pytest.raises(AssertionError, match="database, user 1"):
            assert_no_layer_disagrees(stack, world)
    finally:
        config = alembic_config(migrated["owner"])
        command.downgrade(config, "0001")
        command.upgrade(config, "head")
    assert_no_layer_disagrees(stack, world)  # and the real policy is back
