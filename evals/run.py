"""Score search against questions with known answers. Run with 'make eval'.

The test documents go into a temporary workspace with two temporary users, so your own
documents do not affect the scores, and everything is removed afterwards. Searching uses the
real code, connected as the restricted app role.
"""

import json
import sys
import uuid
from pathlib import Path
from statistics import mean

from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.chunking import chunk_markdown
from app.core.embeddings import Embedder, embed, get_embedder
from app.core.ingest import replace_chunks
from app.core.search import nearest
from app.db.identity import act_as
from app.db.models import Document, Membership, User, Workspace

HERE = Path(__file__).parent
CUTOFFS = (1, 3, 5)
DEPTH = 10  # how far down to look when scoring


def load_golden() -> dict:
    return json.loads((HERE / "golden.json").read_text(encoding="utf-8"))


def corpus_text(name: str) -> str:
    return (HERE / "corpus" / f"{name}.md").read_text(encoding="utf-8")


def may_read(document: dict, user: str) -> bool:
    """Written from the golden file, independently of the code being scored."""
    return document["visibility"] == "workspace" or document["owner"] == user


def scores(ranks: list[int | None]) -> dict:
    """ranks: where the right passage came for each question, None if it did not."""
    found = {f"recall@{k}": mean(r is not None and r <= k for r in ranks) for k in CUTOFFS}
    return {**found, "mrr": mean(1 / r if r else 0 for r in ranks)}


def _create(owner_url: str, golden: dict, embedder: Embedder):
    run = uuid.uuid4().hex[:8]
    users = {name: uuid.uuid4() for name in ("alice", "bob")}
    workspace = uuid.uuid4()
    with Session(create_engine(owner_url)) as session, session.begin():
        for name, user_id in users.items():
            session.add(User(id=user_id, email=f"eval-{name}-{run}@example.com", name=name))
        session.add(Workspace(id=workspace, name=f"eval-{run}"))
        session.flush()
        for user_id in users.values():
            session.add(Membership(workspace_id=workspace, user_id=user_id, role="editor"))
        session.flush()
        for item in golden["documents"]:
            text = corpus_text(item["name"])
            document = Document(
                workspace_id=workspace,
                owner_id=users[item["owner"]],
                title=item["name"],
                content=text,
                visibility=item["visibility"],
                status="ready",
            )
            session.add(document)
            session.flush()
            pieces = chunk_markdown(text)
            vectors = embed(embedder, [piece.text for piece in pieces])
            replace_chunks(session, document, pieces, vectors, embedder.model)
    return users, workspace


def _remove(owner_url: str, users: dict, workspace: uuid.UUID) -> None:
    with Session(create_engine(owner_url)) as session, session.begin():
        session.execute(delete(Document).where(Document.workspace_id == workspace))
        session.execute(delete(Workspace).where(Workspace.id == workspace))
        session.execute(delete(User).where(User.id.in_(users.values())))


def evaluate(owner_url: str, app_url: str, embedder: Embedder) -> dict:
    golden = load_golden()
    documents = {d["name"]: d for d in golden["documents"]}
    users, workspace = _create(owner_url, golden, embedder)
    results, leaks = [], []
    try:
        engine = create_engine(app_url)
        for question in golden["questions"]:
            [vector] = embed(embedder, [question["question"]])
            with Session(engine) as session:
                user_id = users[question["user"]]
                act_as(session, user_id)
                passages = nearest(session, user_id, vector, embedder.model, limit=DEPTH)
            leaks += [
                f"{question['id']}: {p.title}"
                for p in passages
                if not may_read(documents[p.title], question["user"])
            ]
            answer, rank = question["answer"], None
            if answer:
                rank = next(
                    (
                        position
                        for position, p in enumerate(passages, start=1)
                        if p.title == answer["document"] and answer["contains"] in p.text
                    ),
                    None,
                )
            results.append(
                {
                    "id": question["id"],
                    "type": question["type"],
                    "answerable": answer is not None,
                    "rank": rank,
                    "top_similarity": round(passages[0].similarity, 3) if passages else None,
                }
            )
    finally:
        _remove(owner_url, users, workspace)

    answerable = [r for r in results if r["answerable"]]
    return {
        "model": embedder.model,
        "questions": len(results),
        "leaks": leaks,
        "overall": scores([r["rank"] for r in answerable]),
        "by_type": {
            kind: scores([r["rank"] for r in answerable if r["type"] == kind])
            for kind in sorted({r["type"] for r in answerable})
        },
        "results": results,
    }


def report(outcome: dict) -> str:
    def row(name, values):
        return f"{name:<12}" + "".join(f"{v:>10.2f}" for v in values.values())

    lines = [
        f"model: {outcome['model']}   questions: {outcome['questions']}",
        f"{'':<12}" + "".join(f"{name:>10}" for name in outcome["overall"]),
        row("overall", outcome["overall"]),
        *(row(kind, values) for kind, values in outcome["by_type"].items()),
    ]
    missed = [r["id"] for r in outcome["results"] if r["answerable"] and r["rank"] != 1]
    for label, wanted in (("answerable", True), ("no answer", False)):
        top = [r["top_similarity"] for r in outcome["results"] if r["answerable"] is wanted]
        lines.append(f"top similarity, {label}: {min(top):.2f} to {max(top):.2f}")
    lines.append(f"right passage not first: {', '.join(missed) or 'none'}")
    lines.append(f"leaks: {len(outcome['leaks'])} {' '.join(outcome['leaks'])}".rstrip())
    return "\n".join(lines)


def main() -> None:
    settings = get_settings()
    if not settings.migration_database_url:
        raise SystemExit("MIGRATION_DATABASE_URL must be set")
    outcome = evaluate(
        settings.migration_database_url, settings.database_url, get_embedder(settings)
    )
    print(report(outcome))
    saved = HERE / "results" / f"search-{outcome['model'].replace(':', '-')}.json"
    saved.parent.mkdir(exist_ok=True)
    saved.write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
    print(f"saved {saved.relative_to(HERE.parent)}")
    if outcome["leaks"]:
        sys.exit(1)  # a leak fails the run, whatever the other scores say


if __name__ == "__main__":
    main()
