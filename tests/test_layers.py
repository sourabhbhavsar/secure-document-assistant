"""Each layer on its own. Through the API, one layer would hide a bug in the other."""

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core import access
from app.db.identity import act_as
from app.db.models import Document, Membership, Workspace
from seed.load import ALICE, BOB, load, seed_id

pytestmark = pytest.mark.db

SHARED = ["deploy-runbook.md", "engineering-handbook.md"]
EVERYTHING = [*SHARED, "salary-bands-2026.md"]
# No WHERE clause: what a careless query would do.
ALL_TITLES = select(Document.title).order_by(Document.title)


@pytest.fixture
def seeded(migrated):
    load(migrated["owner"], "test-password")
    return migrated


@pytest.mark.parametrize("user, expected", [(ALICE, EVERYTHING), (BOB, SHARED)])
def test_core_rule_holds_without_row_level_security(seeded, user, expected):
    # The owner role bypasses the policies, so only app/core/access.py is filtering here.
    with Session(create_engine(seeded["owner"])) as session:
        titles = [d.title for d in access.list_documents(session, user)]
        salary = access.get_document(session, user, seed_id("salary-bands-2026.md"))
    assert titles == expected
    assert (salary is not None) == (user == ALICE)


@pytest.mark.parametrize("user, expected", [(ALICE, EVERYTHING), (BOB, SHARED)])
def test_database_filters_a_query_that_has_no_where_clause(seeded, user, expected):
    with Session(create_engine(seeded["app"])) as session:
        act_as(session, user)
        assert session.scalars(ALL_TITLES).all() == expected
        assert {m.user_id for m in session.scalars(select(Membership))} == {user}
        assert len(session.scalars(select(Workspace)).all()) == 1


@pytest.mark.parametrize("table", ["documents", "memberships", "workspaces"])
def test_database_shows_nothing_when_no_user_is_set(seeded, table):
    with create_engine(seeded["app"]).connect() as connection:
        assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_identity_does_not_stay_on_a_pooled_connection(seeded):
    engine = create_engine(seeded["app"], pool_size=1, max_overflow=0)
    with Session(engine) as alice:
        act_as(alice, ALICE)
        assert alice.scalars(ALL_TITLES).all() == EVERYTHING
    # The next request gets the very same connection, with no identity on it.
    with Session(engine) as anonymous:
        assert anonymous.scalars(ALL_TITLES).all() == []


def test_identity_survives_a_commit(seeded):
    with Session(create_engine(seeded["app"])) as session:
        act_as(session, BOB)
        session.commit()
        assert session.scalars(ALL_TITLES).all() == SHARED
