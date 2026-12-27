"""Migrations run as the owner role. The API's 'app' role cannot change the schema."""

from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings
from app.db.models import Base

# Tests pass the URL in directly; otherwise it comes from the environment or .env.
url = context.config.get_main_option("sqlalchemy.url") or get_settings().migration_database_url
if not url:
    raise RuntimeError("MIGRATION_DATABASE_URL is not set")

with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
