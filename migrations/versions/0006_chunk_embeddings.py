"""a vector for every chunk

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    # Empty for chunks made before this; 'make reindex' fills them in.
    op.add_column("chunks", sa.Column("embedding", Vector(768)))
    op.add_column("chunks", sa.Column("embedding_model", sa.Text))


def downgrade() -> None:
    op.drop_column("chunks", "embedding_model")
    op.drop_column("chunks", "embedding")
