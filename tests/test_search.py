import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.main import app
from app.core.embeddings import get_embedder
from app.core.ingest import replace_chunks
from app.core.search import nearest
from app.db.models import Document
from seed.load import ALICE, BOB, seed_id
from tests.conftest import FakeEmbedder, bearer, login

pytestmark = pytest.mark.db

SALARY = "salary-bands-2026.md"


def _vector(first: float, second: float) -> list[float]:
    return [first, second] + [0.0] * 766


# The salary file points exactly where the question does; the shared files point elsewhere.
DIRECTIONS = {
    SALARY: _vector(1, 0),
    "engineering-handbook.md": _vector(1, 1),
    "deploy-runbook.md": _vector(0, 1),
}


class Question(FakeEmbedder):
    def embed_documents(self, texts):
        return [_vector(1, 0) for _ in texts]


@pytest.fixture
def indexed(client, migrated):
    with Session(create_engine(migrated["owner"])) as session, session.begin():
        for document in session.scalars(select(Document)):
            piece = type("Piece", (), {"text": document.content, "page": None, "page_end": None})
            vectors = [DIRECTIONS[document.title]]
            replace_chunks(session, document, [piece], vectors, "fake-model")
    app.dependency_overrides[get_embedder] = Question
    return client


def _search(client, email, question="What are the salary bands?"):
    headers = bearer(login(client, email).json()["access_token"])
    return client.post("/search", headers=headers, json={"question": question})


def test_alice_gets_the_closest_passage_first(indexed):
    results = _search(indexed, "alice@example.com").json()
    assert [r["title"] for r in results] == [SALARY, "engineering-handbook.md", "deploy-runbook.md"]
    assert results[0]["similarity"] == pytest.approx(1.0)


def test_bob_gets_nothing_from_alices_file_however_close_it_is(indexed):
    response = _search(indexed, "bob@example.com")
    assert [r["title"] for r in response.json()] == ["engineering-handbook.md", "deploy-runbook.md"]
    assert "CANARY" not in response.text


def test_hidden_passages_do_not_take_up_places_in_the_results(indexed, migrated):
    """Filtering before ranking: with room for one result, Bob still gets one."""
    with Session(create_engine(migrated["owner"])) as session:
        [only] = nearest(session, BOB, _vector(1, 0), "fake-model", limit=1)
    assert only.title == "engineering-handbook.md"


def test_vectors_from_another_model_are_ignored(indexed, migrated):
    with Session(create_engine(migrated["owner"])) as session:
        assert nearest(session, ALICE, _vector(1, 0), "other-model") == []


def test_a_deleted_document_is_no_longer_found(indexed):
    headers = bearer(login(indexed, "alice@example.com").json()["access_token"])
    indexed.delete(f"/documents/{seed_id(SALARY)}", headers=headers)
    assert "CANARY" not in _search(indexed, "alice@example.com").text


def test_an_unreachable_model_is_reported_without_details(indexed):
    class Offline(FakeEmbedder):
        def embed_documents(self, texts):
            raise ConnectionError("secret internal address")

    app.dependency_overrides[get_embedder] = Offline
    response = _search(indexed, "alice@example.com")
    assert response.status_code == 503
    assert "secret" not in response.text


def test_search_needs_a_token_and_a_question(indexed):
    assert indexed.post("/search", json={"question": "x"}).status_code == 401
    assert _search(indexed, "alice@example.com", "").status_code == 422


def test_the_question_is_not_logged(indexed, capsys):
    _search(indexed, "alice@example.com", "PRIVATE-QUESTION about pay")
    logs = capsys.readouterr().out
    assert "/search" in logs
    assert "PRIVATE-QUESTION" not in logs
