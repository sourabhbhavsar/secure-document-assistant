import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.chunking import chunk_markdown
from app.db.models import Document, User
from evals.run import corpus_text, evaluate, load_golden, may_read, report, scores
from tests.conftest import FakeEmbedder


def test_the_answer_key_is_consistent():
    golden = load_golden()
    documents = {d["name"]: d for d in golden["documents"]}
    ids = [q["id"] for q in golden["questions"]]
    assert len(ids) == len(set(ids))
    for question in golden["questions"]:
        answer = question["answer"]
        if answer is None:
            assert question["type"] in ("no_access", "not_covered"), question["id"]
            continue
        # The asker may read it, and the sentence is whole inside one chunk.
        assert may_read(documents[answer["document"]], question["user"]), question["id"]
        chunks = chunk_markdown(corpus_text(answer["document"]))
        assert any(answer["contains"] in c.text for c in chunks), question["id"]


def test_recall_and_mrr():
    assert scores([1, 2, 4, None]) == {
        "recall@1": 0.25,
        "recall@3": 0.5,
        "recall@5": 0.75,
        "mrr": (1 + 0.5 + 0.25) / 4,
    }


def _count(url, model):
    with Session(create_engine(url)) as session:
        return session.scalar(select(func.count()).select_from(model))


@pytest.mark.db
def test_an_eval_run_leaks_nothing_and_cleans_up(migrated):
    before = _count(migrated["owner"], Document), _count(migrated["owner"], User)

    outcome = evaluate(migrated["owner"], migrated["app"], FakeEmbedder())

    assert outcome["leaks"] == []
    assert outcome["questions"] == len(load_golden()["questions"])
    assert "leaks: 0" in report(outcome)
    assert (_count(migrated["owner"], Document), _count(migrated["owner"], User)) == before
