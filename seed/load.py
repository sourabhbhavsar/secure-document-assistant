"""Load the synthetic users and documents. Safe to run more than once.

Runs as the owner role, because the API's role is not allowed to write.
"""

import uuid
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.auth import hash_password
from app.core.chunking import chunk_markdown
from app.core.ingest import replace_chunks
from app.db.models import Document, Membership, User, Workspace

DOCUMENTS = Path(__file__).parent / "documents"


def seed_id(name: str) -> uuid.UUID:
    """The same name always gives the same id, so loading twice updates instead of duplicating."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"secure-document-assistant/{name}")


ALICE, BOB, COMPANY = seed_id("alice"), seed_id("bob"), seed_id("company")


def load(url: str, password: str) -> None:
    password_hash = hash_password(password)
    with Session(create_engine(url)) as session, session.begin():
        for user_id, email, name in [
            (ALICE, "alice@example.com", "Alice (HR)"),
            (BOB, "bob@example.com", "Bob (Engineering)"),
        ]:
            session.merge(User(id=user_id, email=email, name=name, password_hash=password_hash))
        session.merge(Workspace(id=COMPANY, name="Company"))
        session.flush()  # memberships need the users and the workspace to exist
        session.merge(Membership(workspace_id=COMPANY, user_id=ALICE, role="owner"))
        session.merge(Membership(workspace_id=COMPANY, user_id=BOB, role="editor"))
        session.flush()  # documents need their owner's membership
        for title, owner, visibility in [
            ("engineering-handbook.md", ALICE, "workspace"),
            ("deploy-runbook.md", BOB, "workspace"),
            ("salary-bands-2026.md", ALICE, "private"),
        ]:
            text = (DOCUMENTS / title).read_text(encoding="utf-8")
            document = session.merge(
                Document(
                    id=seed_id(title),
                    workspace_id=COMPANY,
                    owner_id=owner,
                    title=title,
                    content=text,
                    visibility=visibility,
                    status="ready",
                )
            )
            session.flush()
            replace_chunks(session, document, chunk_markdown(text))


if __name__ == "__main__":
    settings = get_settings()
    if not settings.migration_database_url or not settings.seed_password:
        raise SystemExit("MIGRATION_DATABASE_URL and SEED_PASSWORD must be set")
    load(settings.migration_database_url, settings.seed_password.get_secret_value())
    print("seed data loaded")
