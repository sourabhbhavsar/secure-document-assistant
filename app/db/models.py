"""The tables. Rules that must always hold are declared here, so the database enforces them."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("owner", "editor", "viewer")
VISIBILITIES = ("workspace", "private")
STATUSES = ("queued", "processing", "ready", "failed")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class Base(DeclarativeBase):
    # Predictable constraint names, so later migrations can refer to them.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        }
    )


class _Row:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class User(_Row, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    # Argon2 hash. A user without one cannot log in.
    password_hash: Mapped[str | None] = mapped_column(Text)


class Workspace(_Row, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(Text)


class Membership(Base):
    """Which user belongs to which workspace, and with what role."""

    __tablename__ = "memberships"
    __table_args__ = (CheckConstraint(_one_of("role", ROLES), name="role"),)

    # The composite primary key allows one membership per user per workspace.
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text)


class Document(_Row, Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_one_of("visibility", VISIBILITIES), name="visibility"),
        CheckConstraint(_one_of("status", STATUSES), name="status"),
        # One copy of a file per owner per workspace.
        UniqueConstraint("workspace_id", "owner_id", "content_hash", name="uq_documents_content"),
        # The owner must be a member of the document's workspace.
        ForeignKeyConstraint(
            ["workspace_id", "owner_id"],
            ["memberships.workspace_id", "memberships.user_id"],
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    # No default: whoever creates a document has to decide who can read it.
    visibility: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    # Where the uploaded file is kept. Empty for the seeded documents.
    storage_key: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None]
    # Times processing has started without finishing.
    attempts: Mapped[int] = mapped_column(server_default="0")
    # Why processing failed. Shown to people who may read the document.
    error: Mapped[str | None] = mapped_column(Text)


class Chunk(_Row, Base):
    """A searchable piece of a document. Who may read it follows from the document."""

    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("document_id", "position", name="uq_chunks_document_id"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    page: Mapped[int | None]  # first page, PDFs only
    page_end: Mapped[int | None]
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    embedding = mapped_column(Vector(768))
    # Names of injection patterns found. A warning only; it never affects who may read.
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    embedding_model: Mapped[str | None] = mapped_column(Text)
