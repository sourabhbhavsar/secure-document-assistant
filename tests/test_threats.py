"""Leak paths from docs/threat-model.md that no other test covers."""

import pytest
from sqlalchemy import create_engine, text

from seed.load import seed_id
from tests.conftest import PASSWORD, bearer, login

pytestmark = pytest.mark.db

# Tables deliberately left without row-level security. The threat model says why.
WITHOUT_RLS = {"users", "alembic_version"}


def test_every_table_has_row_level_security(migrated):
    """A new table that forgets row-level security fails here."""
    query = text(
        "SELECT relname FROM pg_class "
        "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p') "
        "AND NOT relrowsecurity"
    )
    with create_engine(migrated["owner"]).connect() as connection:
        unprotected = set(connection.scalars(query))
    assert unprotected == WITHOUT_RLS


def test_app_role_owns_no_tables(migrated):
    """A table's owner skips its policies, so the API's role must never be one."""
    query = text("SELECT count(*) FROM pg_tables WHERE tableowner = current_user")
    with create_engine(migrated["app"]).connect() as connection:
        assert connection.scalar(query) == 0


def test_logs_hold_no_passwords_tokens_or_document_text(client, capsys):
    token = login(client, "alice@example.com").json()["access_token"]
    login(client, "alice@example.com", "a-wrong-password")
    salary = seed_id("salary-bands-2026.md")
    assert "CANARY" in client.get(f"/documents/{salary}", headers=bearer(token)).text

    logs = capsys.readouterr().out
    assert f"/documents/{salary}" in logs  # guard against checking empty output
    for secret in (PASSWORD, "a-wrong-password", token, "CANARY"):
        assert secret not in logs
