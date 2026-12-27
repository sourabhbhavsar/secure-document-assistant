from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from structlog.testing import capture_logs

from app.api import main
from app.logs import request_context

client = TestClient(main.app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_safe_request_id_is_kept():
    response = client.get("/health", headers={"x-request-id": "abc12345-trace"})
    assert response.headers["x-request-id"] == "abc12345-trace"


def test_unsafe_request_id_is_replaced():
    response = client.get("/health", headers={"x-request-id": 'x" status=200'})
    assert response.headers["x-request-id"] != 'x" status=200'
    assert len(response.headers["x-request-id"]) == 32


def test_ready_reports_an_unreachable_database(monkeypatch):
    unreachable = create_engine("postgresql+psycopg://app:x@127.0.0.1:1/none")
    monkeypatch.setattr(main, "get_engine", lambda: unreachable)
    assert client.get("/ready").status_code == 503


def test_a_crashing_request_is_still_logged_without_its_message():
    app = FastAPI()
    app.middleware("http")(request_context)

    @app.get("/boom")
    def boom():
        raise ValueError("private text")

    with capture_logs() as logs:
        response = TestClient(app, raise_server_exceptions=False).get("/boom")

    assert response.status_code == 500
    assert logs[0]["status"] == 500
    assert logs[0]["error"] == "ValueError"
    assert "private text" not in str(logs)
