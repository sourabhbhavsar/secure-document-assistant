#!/bin/bash
# Runs once, as the owner, when the database is first created.
set -euo pipefail

: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"

# The role the API connects as is not a superuser, owns no tables and cannot bypass
# row-level security. A superuser or table owner would silently skip the policies.
# The password is passed as a psql variable, so it is quoted safely and never written here.
psql -v ON_ERROR_STOP=1 -v app_password="$APP_DB_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE app LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
SQL
