"""chunks, and what the worker role may do

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column("documents", sa.Column("error", sa.Text))
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("document_id", sa.Uuid, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("page", sa.Integer),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "position", name="uq_chunks_document_id"),
    )
    op.execute("ALTER TABLE chunks ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT ON chunks TO app")
    # The subquery is itself filtered by the documents policy, so the rule is not repeated.
    op.execute(
        """
        CREATE POLICY readable_chunks ON chunks FOR SELECT TO app
        USING (EXISTS (SELECT 1 FROM documents d WHERE d.id = chunks.document_id))
        """
    )
    # The worker serves every user, so it sees every document. It gets no access to users or
    # memberships, and cannot change who owns or may read a document.
    op.execute("GRANT SELECT ON documents TO worker")
    op.execute("GRANT UPDATE (content, status, error) ON documents TO worker")
    op.execute("GRANT SELECT, INSERT, DELETE ON chunks TO worker")
    op.execute("CREATE POLICY worker_reads ON documents FOR SELECT TO worker USING (true)")
    op.execute(
        "CREATE POLICY worker_updates ON documents FOR UPDATE TO worker "
        "USING (true) WITH CHECK (true)"
    )
    op.execute("CREATE POLICY worker_chunks ON chunks TO worker USING (true) WITH CHECK (true)")


def downgrade() -> None:
    op.execute("DROP POLICY worker_updates ON documents")
    op.execute("DROP POLICY worker_reads ON documents")
    op.execute("REVOKE ALL ON documents FROM worker")
    op.execute("REVOKE UPDATE (content, status, error) ON documents FROM worker")
    op.drop_table("chunks")
    op.drop_column("documents", "error")
