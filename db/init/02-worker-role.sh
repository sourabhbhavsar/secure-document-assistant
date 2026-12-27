#!/bin/bash
# The background worker's own role. Safe to run again: 'make up' does, so that a database
# created before the worker existed gets the role too.
set -euo pipefail

: "${WORKER_DB_PASSWORD:?WORKER_DB_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 -v worker_password="$WORKER_DB_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
SELECT 'CREATE ROLE worker' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'worker')
\gexec
ALTER ROLE worker LOGIN PASSWORD :'worker_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
SQL
