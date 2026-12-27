"""a chunk may run across pages

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.add_column("chunks", sa.Column("page_end", sa.Integer))
    op.execute("UPDATE chunks SET page_end = page")


def downgrade() -> None:
    op.drop_column("chunks", "page_end")
