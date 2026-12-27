"""row-level security on documents, memberships and workspaces

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"

PROTECTED = ("documents", "memberships", "workspaces")


def upgrade() -> None:
    # NULL when nobody is set, and a comparison with NULL is never true: default deny.
    # After a transaction ends the setting reads back as '', hence NULLIF.
    op.execute(
        """
        CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE
        AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    # The table owner is not subject to these, which is why the API connects as 'app'.
    for table in PROTECTED:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    op.execute(
        """
        CREATE POLICY own_memberships ON memberships FOR SELECT TO app
        USING (user_id = app_user_id())
        """
    )
    op.execute(
        """
        CREATE POLICY member_workspaces ON workspaces FOR SELECT TO app
        USING (EXISTS (
            SELECT 1 FROM memberships m
            WHERE m.workspace_id = workspaces.id AND m.user_id = app_user_id()
        ))
        """
    )
    # The same rule as app/core/access.py, written again on purpose.
    op.execute(
        """
        CREATE POLICY readable_documents ON documents FOR SELECT TO app
        USING (
            EXISTS (
                SELECT 1 FROM memberships m
                WHERE m.workspace_id = documents.workspace_id AND m.user_id = app_user_id()
            )
            AND (documents.visibility = 'workspace' OR documents.owner_id = app_user_id())
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY readable_documents ON documents")
    op.execute("DROP POLICY member_workspaces ON workspaces")
    op.execute("DROP POLICY own_memberships ON memberships")
    for table in PROTECTED:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION app_user_id()")
