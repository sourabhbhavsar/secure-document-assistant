"""count processing attempts, and refuse the same upload twice

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("attempts", sa.Integer, nullable=False, server_default="0")
    )
    op.execute("GRANT UPDATE (attempts) ON documents TO worker")
    # Copies uploaded before this rule are kept; only the oldest keeps its hash.
    op.execute(
        """
        UPDATE documents SET content_hash = NULL WHERE id IN (
            SELECT id FROM (
                SELECT id, row_number() OVER (
                    PARTITION BY workspace_id, owner_id, content_hash ORDER BY created_at, id
                ) AS copy
                FROM documents WHERE content_hash IS NOT NULL
            ) AS copies WHERE copy > 1
        )
        """
    )
    # Per owner: comparing with other people's files would reveal that they have them.
    op.create_unique_constraint(
        "uq_documents_content", "documents", ["workspace_id", "owner_id", "content_hash"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_documents_content", "documents")
    op.execute("REVOKE UPDATE (attempts) ON documents FROM worker")
    op.drop_column("documents", "attempts")
