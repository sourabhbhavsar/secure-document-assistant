"""upload columns, and permission for the app role to add documents

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("status", sa.Text, nullable=False, server_default="queued")
    )
    op.add_column("documents", sa.Column("storage_key", sa.Text))
    op.add_column("documents", sa.Column("content_hash", sa.Text))
    op.add_column("documents", sa.Column("size_bytes", sa.Integer))
    op.create_check_constraint(
        op.f("ck_documents_status"),
        "documents",
        "status IN ('queued', 'processing', 'ready', 'failed')",
    )
    op.execute("UPDATE documents SET status = 'ready'")  # these already have their text
    op.execute("GRANT INSERT ON documents TO app")
    # You may only add a document as yourself, to a workspace where you may write.
    op.execute(
        """
        CREATE POLICY upload_documents ON documents FOR INSERT TO app
        WITH CHECK (
            documents.owner_id = app_user_id()
            AND EXISTS (
                SELECT 1 FROM memberships m
                WHERE m.workspace_id = documents.workspace_id
                  AND m.user_id = app_user_id()
                  AND m.role IN ('owner', 'editor')
            )
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY upload_documents ON documents")
    op.execute("REVOKE INSERT ON documents FROM app")
    op.drop_constraint(op.f("ck_documents_status"), "documents")
    for column in ("size_bytes", "content_hash", "storage_key", "status"):
        op.drop_column("documents", column)
