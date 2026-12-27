"""Load the synthetic users and documents. Safe to run more than once.

Runs as the owner role, because the API's role is not allowed to write.
"""

import uuid
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Document, Membership, User, Workspace

DOCUMENTS = Path(__file__).parent / "documents"


def seed_id(name: str) -> uuid.UUID:
    """The same name always gives the same id, so loading twice updates instead of duplicating."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"secure-document-assistant/{name}")


ALICE, BOB, COMPANY = seed_id("alice"), seed_id("bob"), seed_id("company")


def load(url: str) -> None:
    with Session(create_engine(url)) as session, session.begin():
        session.merge(User(id=ALICE, email="alice@example.com", name="Alice (HR)"))
        session.merge(User(id=BOB, email="bob@example.com", name="Bob (Engineering)"))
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
            session.merge(
                Document(
                    id=seed_id(title),
                    workspace_id=COMPANY,
                    owner_id=owner,
                    title=title,
                    content=(DOCUMENTS / title).read_text(encoding="utf-8"),
                    visibility=visibility,
                )
            )


if __name__ == "__main__":
    owner_url = get_settings().migration_database_url
    if not owner_url:
        raise SystemExit("MIGRATION_DATABASE_URL is not set")
    load(owner_url)
    print("seed data loaded")
