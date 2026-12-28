"""permission for the app role to delete documents

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("GRANT DELETE ON documents TO app")
    # The same rule as can_delete in app/core/access.py. Chunks go with their document,
    # through the foreign key, so the app needs no right to delete them itself.
    op.execute(
        """
        CREATE POLICY delete_documents ON documents FOR DELETE TO app
        USING (EXISTS (
            SELECT 1 FROM memberships m
            WHERE m.workspace_id = documents.workspace_id
              AND m.user_id = app_user_id()
              AND (
                  documents.owner_id = app_user_id()
                  OR (m.role = 'owner' AND documents.visibility = 'workspace')
              )
        ))
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY delete_documents ON documents")
    op.execute("REVOKE DELETE ON documents FROM app")
