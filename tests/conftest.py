"""Database tests run against a real Postgres in a throwaway container, never a mock."""

import os
from pathlib import Path

import psycopg
import pytest

INIT_SQL = Path(__file__).parent.parent / "db" / "init" / "01-app-role.sql"


@pytest.fixture(scope="session")
def postgres():
    """Yields SQLAlchemy URLs for the owner role and the restricted app role."""
    from testcontainers.community.postgres import PostgresContainer

    try:
        container = PostgresContainer(
            "pgvector/pgvector:pg17",
            username="owner",
            password="owner-dev-only",
            dbname="documents",
        ).start()
    except Exception as error:
        # A skipped security test looks like a passing one, so CI must never skip.
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Docker is not available: {error}")

    try:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(5432)
        location = f"{host}:{port}/documents"
        owner = f"owner:owner-dev-only@{location}"
        with psycopg.connect(f"postgresql://{owner}", autocommit=True) as connection:
            connection.execute(INIT_SQL.read_text())
        yield {
            "owner": f"postgresql+psycopg://{owner}",
            "app": f"postgresql+psycopg://app:change-me@{location}",
        }
    finally:
        container.stop()
