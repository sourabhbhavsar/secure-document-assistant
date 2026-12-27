import pytest
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.db


def test_app_role_cannot_bypass_row_level_security(postgres):
    """If this fails, every row-level security test after it proves nothing."""
    with create_engine(postgres["app"]).connect() as connection:
        row = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert tuple(row) == (False, False)


def test_pgvector_is_installed(postgres):
    with create_engine(postgres["app"]).connect() as connection:
        version = connection.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
    assert version
