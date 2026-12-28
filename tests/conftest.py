"""Database tests run against a real Postgres in a throwaway container, never a mock."""

import os
import secrets
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.main import app
from app.config import Settings, get_settings
from app.core.queue import get_queue
from app.core.storage import get_storage
from app.db.engine import get_session
from seed.load import load

ROOT = Path(__file__).parent.parent
INIT_DIR = ROOT / "db" / "init"
SECRET = "t" * 40
PASSWORD = "test-password"


@pytest.fixture(scope="session")
def postgres():
    """Yields SQLAlchemy URLs for the owner role and the restricted app role."""
    from testcontainers.community.postgres import PostgresContainer

    owner_password = secrets.token_hex(16)
    app_password = secrets.token_hex(16)
    worker_password = secrets.token_hex(16)
    try:
        container = (
            PostgresContainer(
                "pgvector/pgvector:pg17",
                username="owner",
                password=owner_password,
                dbname="documents",
            )
            .with_env("APP_DB_PASSWORD", app_password)
            .with_env("WORKER_DB_PASSWORD", worker_password)
            .with_volume_mapping(str(INIT_DIR), "/scripts", mode="ro")
            .start()
        )
    except Exception as error:
        # A skipped security test looks like a passing one, so CI must never skip.
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Docker is not available: {error}")

    try:
        # Run the same scripts that Docker Compose runs, so the tests check the real setup.
        for script in ("01-app-role.sh", "02-worker-role.sh"):
            code, output = container.exec(["bash", f"/scripts/{script}"])
            if code != 0:
                raise RuntimeError(f"database setup failed: {output.decode()}")
        host = container.get_container_host_ip()
        port = container.get_exposed_port(5432)
        location = f"{host}:{port}/documents"
        yield {
            "owner": f"postgresql+psycopg://owner:{owner_password}@{location}",
            "app": f"postgresql+psycopg://app:{app_password}@{location}",
            "worker": f"postgresql+psycopg://worker:{worker_password}@{location}",
        }
    finally:
        container.stop()


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture(scope="session")
def migrated(postgres):
    """The same database with all migrations applied."""
    command.upgrade(alembic_config(postgres["owner"]), "head")
    return postgres


class MemoryStorage:
    def __init__(self):
        self.files = {}
        self.fail_deletes = False

    def put(self, key, data):
        self.files[key] = data

    def get(self, key):
        return self.files[key]

    def delete(self, key):
        if self.fail_deletes:
            raise ConnectionError("storage is down")
        self.files.pop(key, None)


@pytest.fixture
def storage():
    return MemoryStorage()


class MemoryQueue:
    def __init__(self):
        self.jobs, self.file_deletes, self.broken = [], [], False
        self.active = set()

    def enqueue(self, document_id):
        if self.broken:
            raise ConnectionError("queue is down")
        self.jobs.append(document_id)

    def is_active(self, document_id):
        return document_id in self.active

    def release_abandoned(self):
        pass

    def enqueue_file_delete(self, key):
        self.file_deletes.append(key)


@pytest.fixture
def queue():
    return MemoryQueue()


class FakeEmbedder:
    """Stands in for the model, so tests need no Ollama."""

    model = "fake-model"

    def embed_documents(self, texts):
        return [[float(len(text))] + [1.0] * 767 for text in texts]


@pytest.fixture
def client(migrated, storage, queue):
    """The real API, connected as the restricted app role, with the seed data loaded."""
    load(migrated["owner"], PASSWORD)
    engine = create_engine(migrated["app"])

    def session():
        with Session(engine) as s:
            yield s

    settings = Settings(_env_file=None, database_url=migrated["app"], jwt_secret=SECRET)
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_queue] = lambda: queue
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email, password=PASSWORD):
    return client.post("/login", json={"email": email, "password": password})


def bearer(token):
    return {"authorization": f"Bearer {token}"}
